"""
tts.py — Tekst-naar-spraak. Default: Piper (lokaal, FOSS). Optioneel: edge-tts.

speak() is BLOCKING: pas wanneer het audio-bestand uitgespeeld is keert hij terug.
Zo kan main.py veilig de mic weer activeren zonder feedback-loop.
"""

from __future__ import annotations

import logging
import os
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Optional

import numpy as np
import sounddevice as sd

log = logging.getLogger("bep.tts")


class TTSError(Exception):
    pass


class TTS:
    def __init__(self, settings: dict):
        self.engine = settings.get("engine", "piper").lower()
        self.piper_model = settings.get("piper_model", "models/nl_NL-mls-medium.onnx")
        self.edge_voice = settings.get("edge_voice", "nl-NL-ColetteNeural")
        self._piper = None
        if self.engine == "piper":
            self._init_piper()

    def _init_piper(self):
        try:
            from piper import PiperVoice
        except Exception as e:
            log.error("piper-tts niet beschikbaar: %s", e)
            return
        model_path = Path(self.piper_model)
        if not model_path.exists():
            log.error("Piper model niet gevonden: %s — val terug op espeak-ng", model_path)
            return
        try:
            self._piper = PiperVoice.load(str(model_path))
            log.info("Piper geladen: %s", model_path)
        except Exception as e:
            log.error("Piper laden faalde: %s", e)
            self._piper = None

    # ---- Public --------------------------------------------------------

    def speak(self, text: str):
        text = (text or "").strip()
        if not text:
            return
        log.info("TTS spreekt: %r", text)
        try:
            if self.engine == "edge":
                self._speak_edge(text)
            elif self.engine == "piper" and self._piper is not None:
                self._speak_piper(text)
            else:
                self._speak_espeak(text)
        except Exception as e:
            log.error("TTS faalde (%s) — fallback espeak-ng: %s", self.engine, e)
            try:
                self._speak_espeak(text)
            except Exception as e2:
                log.error("Espeak fallback faalde ook: %s", e2)
        log.info("TTS klaar")

    # ---- Piper ---------------------------------------------------------

    def _speak_piper(self, text: str):
        assert self._piper is not None
        sample_rate = self._piper.config.sample_rate
        # PiperVoice.synthesize_stream_raw → iterator van int16 bytes
        chunks = b"".join(self._piper.synthesize_stream_raw(text))
        if not chunks:
            return
        audio = np.frombuffer(chunks, dtype=np.int16).astype(np.float32) / 32768.0
        sd.play(audio, samplerate=sample_rate, blocking=True)

    # ---- Edge ----------------------------------------------------------

    def _speak_edge(self, text: str):
        import asyncio
        import edge_tts

        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
            tmp = f.name

        async def _run():
            communicate = edge_tts.Communicate(text, self.edge_voice)
            await communicate.save(tmp)

        try:
            asyncio.run(_run())
            # Speel af via ffplay (snelle, blocking weergave)
            subprocess.run(
                ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", tmp],
                check=True,
            )
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass

    # ---- Espeak fallback ----------------------------------------------

    def _speak_espeak(self, text: str):
        subprocess.run(
            ["espeak-ng", "-v", "nl", "-s", "160", text],
            check=True,
        )
