"""
main.py — Entrypoint voor Bep MVP.

Initialiseert audio, STT, matcher, TTS en UI. Draait de hoofdloop op een
background-thread; UI draait op de main-thread (tkinter vereist dit).

Flow per utterance:
    1. Mic AAN, status=LISTENING
    2. VAD detecteert einde → audio chunk
    3. Mic UIT, status=PROCESSING
    4. Whisper → text + confidence
    5. matcher → reaction
    6. status=SPEAKING, TTS spreekt, UI toont reaction
    7. TTS klaar → mic weer AAN
"""

from __future__ import annotations

import logging
import signal
import sys
import threading
import time
from pathlib import Path

import numpy as np

from api import BepAPI
from audio import AudioCapture, AudioConfig
from matcher import TriggerMatcher
from stt import WhisperSTT
from tts import TTS
from ui import BepUI, UICallbacks

# ---- Logging -----------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s %(name)-12s %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("bep.main")

ROOT = Path(__file__).parent
TRIGGERS_PATH = ROOT / "triggers.json"


class Bep:
    def __init__(self):
        self._stop = threading.Event()
        self._worker: threading.Thread | None = None
        self.awake = False  # Sleep state: False = sleeping, True = awake

        # Matcher (laadt settings)
        self.matcher = TriggerMatcher(TRIGGERS_PATH)
        s = self.matcher.settings

        self.confidence_threshold = float(s.get("confidence_threshold", 0.6))
        self.mute_during_tts = bool(s.get("mute_mic_during_tts", True))
        self.speak_fallback = bool(s.get("speak_fallback", False))
        sample_rate = int(s.get("sample_rate", 16000))

        # UI eerst zodat we errors kunnen tonen
        self.ui = BepUI(UICallbacks(
            on_toggle_noise=self.toggle_noise,
            on_test_mic=self.test_mic,
            on_test_tts=self.test_tts,
            on_quit=self.shutdown,
        ))

        # Audio
        try:
            self.audio = AudioCapture(
                AudioConfig(
                    sample_rate=sample_rate,
                    device=s.get("mic_device"),
                    vad_aggressiveness=int(s.get("vad_aggressiveness", 2)),
                    silence_ms=int(s.get("vad_silence_ms", 700)),
                    min_utterance_ms=int(s.get("vad_min_utterance_ms", 400)),
                    noise_cancel=bool(s.get("noise_cancel", True)),
                ),
                level_cb=self._on_level,
            )
        except Exception as e:
            log.error("Audio init faalde: %s", e)
            self.ui.show_error(f"Mic-fout: {e}")
            self.audio = None

        # STT
        try:
            self.stt = WhisperSTT(
                model_size=s.get("whisper_model", "base"),
                language=s.get("language", "nl"),
            )
        except Exception as e:
            log.error("STT init faalde: %s", e)
            self.ui.show_error(f"Whisper-fout: {e}")
            self.stt = None

        # TTS
        try:
            self.tts = TTS(s.get("tts", {}))
        except Exception as e:
            log.error("TTS init faalde: %s", e)
            self.tts = None

        # API server
        api_port = int(s.get("api_port", 5000))
        self.api = BepAPI(self, host="0.0.0.0", port=api_port)
        log.info("API server geconfigureerd op 0.0.0.0:%d (netwerkwijd toegankelijk)", api_port)

        self.ui.set_noise_cancel(s.get("noise_cancel", True))

    # ---- Callbacks vanuit UI ------------------------------------------

    def toggle_noise(self):
        if not self.audio:
            return
        new_state = not self.audio.cfg.noise_cancel
        self.audio.set_noise_cancel(new_state)
        self.ui.set_noise_cancel(new_state)

    def test_mic(self):
        if not self.audio:
            self.ui.show_error("Geen mic beschikbaar")
            return
        log.info("Mic-test: spreek een korte zin in…")
        # Forceer een snelle capture: 2 sec lezen
        threading.Thread(target=self._do_mic_test, daemon=True).start()

    def _do_mic_test(self):
        if not self.audio or not self.stt:
            return
        old_status = "test"
        self.ui.set_status("PROCESSING")
        # Wacht tot er een utterance binnenkomt (max 6s)
        deadline = time.time() + 6
        utter = None
        while time.time() < deadline:
            utter = self.audio.get_utterance(timeout=0.5)
            if utter is not None:
                break
        if utter is None:
            self.ui.update_stt("(geen audio gedetecteerd)", 0.0)
        else:
            res = self.stt.transcribe(utter, self.audio.cfg.sample_rate)
            if res:
                self.ui.update_stt(res.text, res.confidence)
        self.ui.set_status("LISTENING")

    def test_tts(self):
        if not self.tts:
            self.ui.show_error("TTS niet beschikbaar")
            return
        threading.Thread(
            target=lambda: self._safe_speak("Test, één twee drie. Bep werkt."),
            daemon=True,
        ).start()

    # ---- Main loop ----------------------------------------------------

    def start(self):
        if not (self.audio and self.stt and self.tts):
            log.error("Kan niet starten — kritieke component ontbreekt")
            self.ui.show_error("Init faalde — zie terminal")
            return

        try:
            self.audio.start()
        except Exception as e:
            self.ui.show_error(f"Mic kan niet starten: {e}")
            return

        self._worker = threading.Thread(target=self._loop, daemon=True)
        self._worker.start()

        # Start API server
        self.api.start()

    def _loop(self):
        log.info("Hoofdloop gestart")
        self.ui.set_status("LISTENING")
        self.ui.set_mic_status(True)

        while not self._stop.is_set():
            utter = self.audio.get_utterance(timeout=0.5)
            if utter is None:
                continue
            if self.audio.is_muted():
                continue  # zou niet mogen, maar safety

            self._handle_utterance(utter)

        log.info("Hoofdloop gestopt")

    def _handle_utterance(self, audio: np.ndarray):
        # --- PROCESSING ---
        self.ui.set_status("PROCESSING")
        log.info("Utterance ontvangen (%.2fs)",
                 len(audio) / self.audio.cfg.sample_rate)

        result = self.stt.transcribe(audio, self.audio.cfg.sample_rate)
        if not result or not result.text:
            log.info("Lege STT-output, terug naar LISTENING")
            self.ui.update_stt("", 0.0)
            self.ui.set_status("LISTENING")
            return

        self.ui.update_stt(result.text, result.confidence)

        if result.confidence < self.confidence_threshold:
            log.info("Confidence %.2f < drempel %.2f — genegeerd",
                     result.confidence, self.confidence_threshold)
            self.ui.update_match([], is_fallback=False)
            self.ui.set_status("LISTENING")
            return

        # --- SLEEP/AWAKE LOGIC ---
        if not self.awake:
            # Slaapmode: check voor wakeword
            if self.matcher.check_wakeword(result.text):
                # Wakeword herkend: wakker worden
                self.awake = True
                reaction = self.matcher.get_wakeword_response()
                reaction_short = "Wakker!"
                log.info("WAKEWORD HERKEND — Bep wordt wakker!")
                self._speak_reaction(reaction, reaction_short)
                self.ui.set_status("LISTENING")
                return
            else:
                # Geen wakeword: slaapgeluid geven
                sleep_reaction = self.matcher.get_sleep_response()
                log.info("Slaapmode: geen wakeword herkend, slaapgeluid")
                self._speak_reaction(sleep_reaction, "Zzz")
                self.ui.set_status("LISTENING")
                return

        # --- MATCH (only when awake) ---
        match = self.matcher.match(result.text)
        self.ui.update_match(match.matched_keywords, match.is_fallback)
        log.info("Match: idx=%d fallback=%s keywords=%s",
                 match.trigger_index, match.is_fallback, match.matched_keywords)

        # Optioneel fallback niet uitspreken
        if match.is_fallback and not self.speak_fallback:
            log.info("Fallback — niet uitgesproken")
            self.ui.set_status("LISTENING")
            return

        # --- SPEAK ---
        self._speak_reaction(match.reaction, match.reaction_short)
        self.ui.set_status("LISTENING")

    def _speak_reaction(self, reaction: str, reaction_short: str):
        if self.mute_during_tts:
            self.audio.set_muted(True)
            self.ui.set_mic_status(False)

        self.ui.set_status("SPEAKING")
        self.ui.show_reaction(reaction, reaction_short)
        self._safe_speak(reaction)

        # Korte buffer zodat speaker-echo wegsterft
        time.sleep(0.2)

        if self.mute_during_tts:
            self.audio.set_muted(False)
            self.ui.set_mic_status(True)

    def _safe_speak(self, text: str):
        try:
            self.tts.speak(text)
        except Exception as e:
            log.error("TTS-uitvoer faalde: %s", e)

    # ---- VU-meter ------------------------------------------------------

    def _on_level(self, level: float):
        self.ui.update_level(level)

    # ---- Shutdown ------------------------------------------------------

    def shutdown(self, *_):
        log.info("Shutdown…")
        self._stop.set()
        if self.audio:
            self.audio.stop()
        self.api.stop()
        self.ui.destroy()


def main():
    bep = Bep()

    signal.signal(signal.SIGINT, lambda *_: bep.shutdown())
    signal.signal(signal.SIGTERM, lambda *_: bep.shutdown())

    bep.start()
    try:
        bep.ui.run()
    finally:
        bep.shutdown()


if __name__ == "__main__":
    main()
