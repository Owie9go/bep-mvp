"""
audio.py — Mic capture met noise reduction en VAD-gebaseerde utterance detectie.

Levert per utterance één numpy float32 array (mono, 16 kHz) terug aan de caller.
De mic wordt extern (vanuit main.py) gemute tijdens TTS via `set_muted(True/False)`.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from dataclasses import dataclass
from typing import Optional

import numpy as np
import sounddevice as sd
import webrtcvad

try:
    import noisereduce as nr
    HAS_NR = True
except Exception:
    HAS_NR = False

log = logging.getLogger("bep.audio")

FRAME_MS = 30  # webrtcvad accepteert 10/20/30 ms


@dataclass
class AudioConfig:
    sample_rate: int = 16000
    device: Optional[object] = None
    vad_aggressiveness: int = 2
    silence_ms: int = 700
    min_utterance_ms: int = 400
    noise_cancel: bool = True


class AudioCapture:
    def __init__(self, cfg: AudioConfig, level_cb=None):
        self.cfg = cfg
        self.vad = webrtcvad.Vad(cfg.vad_aggressiveness)
        self._frame_samples = int(cfg.sample_rate * FRAME_MS / 1000)
        self._raw_q: "queue.Queue[bytes]" = queue.Queue()
        self._utter_q: "queue.Queue[np.ndarray]" = queue.Queue()
        self._stream: Optional[sd.RawInputStream] = None
        self._muted = threading.Event()
        self._stop = threading.Event()
        self._worker: Optional[threading.Thread] = None
        self._level_cb = level_cb
        self._noise_profile: Optional[np.ndarray] = None

    # ---- Public API ----------------------------------------------------

    def start(self):
        try:
            self._stream = sd.RawInputStream(
                samplerate=self.cfg.sample_rate,
                blocksize=self._frame_samples,
                device=self.cfg.device,
                channels=1,
                dtype="int16",
                callback=self._sd_callback,
            )
            self._stream.start()
        except Exception as e:
            log.error("Kon mic niet openen: %s", e)
            raise

        self._worker = threading.Thread(target=self._utterance_loop, daemon=True)
        self._worker.start()
        log.info("AudioCapture gestart (device=%s, sr=%d)",
                 self.cfg.device, self.cfg.sample_rate)

    def stop(self):
        self._stop.set()
        if self._stream:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass

    def set_muted(self, muted: bool):
        if muted:
            self._muted.set()
        else:
            # Bij unmute: queue leegmaken zodat we niet oude audio verwerken
            with self._raw_q.mutex:
                self._raw_q.queue.clear()
            self._muted.clear()
        log.debug("Mic muted=%s", muted)

    def is_muted(self) -> bool:
        return self._muted.is_set()

    def set_noise_cancel(self, enabled: bool):
        self.cfg.noise_cancel = enabled
        log.info("Noise cancel: %s", enabled)

    def get_utterance(self, timeout: float = 0.5) -> Optional[np.ndarray]:
        try:
            return self._utter_q.get(timeout=timeout)
        except queue.Empty:
            return None

    # ---- Internal ------------------------------------------------------

    def _sd_callback(self, indata, frames, time_info, status):
        if status:
            log.debug("sounddevice status: %s", status)
        if self._muted.is_set():
            return
        # bytes-frame voor VAD
        self._raw_q.put(bytes(indata))

    def _utterance_loop(self):
        silence_frames_needed = self.cfg.silence_ms // FRAME_MS
        min_frames = self.cfg.min_utterance_ms // FRAME_MS

        in_speech = False
        speech_frames: list[bytes] = []
        silence_run = 0

        while not self._stop.is_set():
            try:
                frame = self._raw_q.get(timeout=0.2)
            except queue.Empty:
                continue

            # VU-meter callback
            if self._level_cb is not None:
                try:
                    pcm = np.frombuffer(frame, dtype=np.int16)
                    level = float(np.abs(pcm).mean()) / 32768.0
                    self._level_cb(level)
                except Exception:
                    pass

            try:
                is_speech = self.vad.is_speech(frame, self.cfg.sample_rate)
            except Exception:
                is_speech = False

            if is_speech:
                speech_frames.append(frame)
                silence_run = 0
                if not in_speech:
                    in_speech = True
                    log.debug("VAD: speech start")
            else:
                if in_speech:
                    speech_frames.append(frame)  # trailing silence
                    silence_run += 1
                    if silence_run >= silence_frames_needed:
                        # Einde utterance
                        if len(speech_frames) >= min_frames:
                            audio = self._frames_to_float(speech_frames)
                            if self.cfg.noise_cancel:
                                audio = self._denoise(audio)
                            log.debug("VAD: utterance end (%d frames)",
                                      len(speech_frames))
                            self._utter_q.put(audio)
                        in_speech = False
                        speech_frames = []
                        silence_run = 0

    def _frames_to_float(self, frames: list[bytes]) -> np.ndarray:
        pcm = np.frombuffer(b"".join(frames), dtype=np.int16)
        return pcm.astype(np.float32) / 32768.0

    def _denoise(self, audio: np.ndarray) -> np.ndarray:
        if not HAS_NR:
            return audio
        try:
            return nr.reduce_noise(
                y=audio,
                sr=self.cfg.sample_rate,
                stationary=True,
                prop_decrease=0.85,
            ).astype(np.float32)
        except Exception as e:
            log.warning("Noise reduce faalde: %s", e)
            return audio
