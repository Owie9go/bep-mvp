"""
stt.py — Chunk-based Whisper transcriptie via faster-whisper (CPU).
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import Optional

import numpy as np

from faster_whisper import WhisperModel

log = logging.getLogger("bep.stt")


@dataclass
class STTResult:
    text: str
    confidence: float  # 0..1, afgeleid van avg_logprob


class WhisperSTT:
    def __init__(self, model_size: str = "base", language: str = "nl"):
        log.info("Whisper model laden: %s (CPU int8)", model_size)
        self.model = WhisperModel(
            model_size,
            device="cpu",
            compute_type="int8",
        )
        self.language = language

    def transcribe(self, audio: np.ndarray, sample_rate: int = 16000) -> Optional[STTResult]:
        if audio is None or len(audio) == 0:
            return None
        if sample_rate != 16000:
            log.warning("STT verwacht 16 kHz audio, kreeg %d", sample_rate)

        try:
            segments, info = self.model.transcribe(
                audio,
                language=self.language,
                vad_filter=False,
                beam_size=1,
                temperature=0.0,
                condition_on_previous_text=False,
            )
            segs = list(segments)
        except Exception as e:
            log.error("Whisper fout: %s", e)
            return None

        if not segs:
            return STTResult(text="", confidence=0.0)

        text = " ".join(s.text.strip() for s in segs).strip()
        # avg_logprob is typisch -1..0; map naar 0..1
        avg_lp = sum(s.avg_logprob for s in segs) / len(segs)
        conf = float(math.exp(avg_lp))  # exp(logprob) ≈ kans
        conf = max(0.0, min(1.0, conf))

        log.info("STT: %r (conf=%.2f)", text, conf)
        return STTResult(text=text, confidence=conf)
