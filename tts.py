"""
tts.py — Tekst-naar-spraak. Default: Piper (lokaal, FOSS). Optioneel: edge-tts.

speak() is BLOCKING: pas wanneer het audio-bestand uitgespeeld is keert hij terug.
Zo kan main.py veilig de mic weer activeren zonder feedback-loop.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import tempfile
import urllib.request
from pathlib import Path

import numpy as np
import sounddevice as sd

log = logging.getLogger("bep.tts")


def _load_dotenv(env_path: Path | str = Path(__file__).parent / ".env") -> None:
    path = Path(env_path)
    if not path.exists():
        return

    try:
        with path.open("r", encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line or line.startswith("#"):
                    continue
                if "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip()
                if not key:
                    continue
                if ((value.startswith('"') and value.endswith('"')) or
                        (value.startswith("'") and value.endswith("'"))):
                    value = value[1:-1]
                if key not in os.environ:
                    os.environ[key] = value
    except Exception as e:
        log.debug("Kon .env niet laden: %s", e)


class TTSError(Exception):
    pass


class TTS:
    def __init__(self, settings: dict):
        _load_dotenv()
        self.engine = settings.get("engine", "piper").lower()
        self.piper_model = settings.get("piper_model", "models/nl_NL-mls-medium.onnx")
        self.edge_voice = settings.get("edge_voice", "nl-NL-ColetteNeural")
        self.eleven_voice = (
            settings.get("eleven_voice")
            or (settings.get("elevenlabs") or {}).get("voice")
            or "alloy"
        )
        self.eleven_api_key = (
            settings.get("elevenlabs_api_key")
            or os.getenv("ELEVEN_LABS_API_KEY")
            or os.getenv("ELEVENLABS_API_KEY")
        )
        self._piper = None
        if self.engine == "piper":
            self._init_piper()
        elif self.engine == "elevenlabs":
            self._init_elevenlabs()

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
            log.info("TTS setting: %r", self.engine)
            if self.engine == "edge":
                self._speak_edge(text)
            elif self.engine == "piper" and self._piper is not None:
                self._speak_piper(text)
            elif self.engine == "elevenlabs" and self.eleven_api_key:
                self._speak_elevenlabs(text)
            else:
                self._speak_espeak(text)
        except Exception as e:
            log.error("TTS faalde (%s) — fallback espeak-ng: %s", self.engine, e)
            try:
                self._speak_espeak(text)
            except Exception as e2:
                log.error("Espeak fallback faalde ook: %s", e2)
        log.info("TTS klaar")

    def _init_elevenlabs(self):
        if not self.eleven_api_key:
            log.error(
                "ELEVEN_LABS_API_KEY niet gevonden in de omgeving."
                " Stel ELEVEN_LABS_API_KEY in voor engine=elevenlabs"
            )
        else:
            log.info("ElevenLabs API sleutel gevonden via omgeving")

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

    # ---- ElevenLabs -----------------------------------------------------

    def _speak_elevenlabs(self, text: str):
        log.info("ElevenLabs API key binnen: %s", self.eleven_api_key)
        if not self.eleven_api_key:
            raise TTSError("ELEVEN_LABS_API_KEY is niet ingesteld")

        endpoint = f"https://api.elevenlabs.io/v1/text-to-speech/{self.eleven_voice}"
        payload = json.dumps({"text": text}).encode("utf-8")
        request = urllib.request.Request(
            endpoint,
            data=payload,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Accept": "audio/mpeg",
                "xi-api-key": self.eleven_api_key,
            },
        )   

        with urllib.request.urlopen(request, timeout=60) as response:
            audio_data = response.read()

        subprocess.run(
            ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", "-i", "pipe:0"],
            input=audio_data,
            check=True,
        )

    # ---- Espeak fallback ----------------------------------------------

    def _speak_espeak(self, text: str):
        subprocess.run(
            ["espeak-ng", "-v", "nl", "-s", "160", text],
            check=True,
        )
