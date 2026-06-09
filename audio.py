"""
audio.py — Mic capture met simpele 10-seconde cyclus en noise reduction.

Neemt continu op in 10-seconde fragmenten, verwerkt ze dan en herhaalt.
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

try:
    import noisereduce as nr
    HAS_NR = True
except Exception:
    HAS_NR = False

log = logging.getLogger("bep.audio")

FRAME_MS = 30  # frame grootte
SEGMENT_SECONDS = 10  # 10 seconde opname per cyclus


@dataclass
class AudioConfig:
    sample_rate: int = 16000
    device: Optional[object] = None
    vad_aggressiveness: int = 2  # ignored (kept for compatibility)
    silence_ms: int = 700  # ignored (kept for compatibility)
    min_utterance_ms: int = 400  # ignored (kept for compatibility)
    noise_cancel: bool = True


class AudioCapture:
    def __init__(self, cfg: AudioConfig, level_cb=None):
        self.cfg = cfg
        self._frame_samples = int(cfg.sample_rate * FRAME_MS / 1000)
        self._raw_q: "queue.Queue[bytes]" = queue.Queue()
        self._utter_q: "queue.Queue[np.ndarray]" = queue.Queue()
        self._stream: Optional[sd.RawInputStream] = None
        self._muted = threading.Event()
        self._stop = threading.Event()
        self._worker: Optional[threading.Thread] = None
        self._level_cb = level_cb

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
        log.info("AudioCapture gestart: 10-seconde cyclus (device=%s, sr=%d)",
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
            # Bij unmute: queue leegmaken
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
        self._raw_q.put(bytes(indata))

    def _utterance_loop(self):
        # Simpel: verzamel 10 seconden audio, dan doorsturen
        frames_per_segment = int(SEGMENT_SECONDS * self.cfg.sample_rate / self._frame_samples)
        
        while not self._stop.is_set():
            frames: list[bytes] = []
            frame_count = 0
            
            # Verzamel 10 seconden
            while frame_count < frames_per_segment and not self._stop.is_set():
                try:
                    frame = self._raw_q.get(timeout=0.5)
                    frames.append(frame)
                    
                    # VU-meter callback
                    if self._level_cb is not None:
                        try:
                            pcm = np.frombuffer(frame, dtype=np.int16)
                            level = float(np.abs(pcm).mean()) / 32768.0
                            self._level_cb(level)
                        except Exception:
                            pass
                    
                    frame_count += 1
                except queue.Empty:
                    continue
            
            # Zend 10-seconde fragment door
            if frames:
                audio = self._frames_to_float(frames)
                if self.cfg.noise_cancel:
                    audio = self._denoise(audio)
                log.debug("10-seconde segment verzonden (%d frames, %.1f sec)",
                          len(frames), len(audio) / self.cfg.sample_rate)
                self._utter_q.put(audio)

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
