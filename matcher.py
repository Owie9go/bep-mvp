"""
matcher.py — Laadt triggers.json (hot-reload bij elke match-call) en zoekt
keywords in een STT-zin. Ondersteunt 'any', 'all' en 'fuzzy' modes.
"""

from __future__ import annotations

import json
import logging
import random
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from rapidfuzz import fuzz

log = logging.getLogger("bep.matcher")


@dataclass
class MatchResult:
    reaction: str
    reaction_short: str
    matched_keywords: list[str]
    trigger_index: int  # -1 = fallback
    is_fallback: bool


def _normalize(s: str) -> str:
    s = s.lower()
    s = re.sub(r"[^\wáéíóúëïöüàèìòù\s-]", " ", s, flags=re.UNICODE)
    s = re.sub(r"\s+", " ", s).strip()
    return s


class TriggerMatcher:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._mtime: float = 0.0
        self._data: dict = {}
        self._last_fire: dict[int, float] = {}  # trigger_index -> timestamp
        self.reload(force=True)

    # ---- Loading -------------------------------------------------------

    def reload(self, force: bool = False) -> bool:
        try:
            mtime = self.path.stat().st_mtime
        except FileNotFoundError:
            log.error("triggers.json niet gevonden: %s", self.path)
            return False

        if not force and mtime == self._mtime:
            return False

        try:
            with self.path.open("r", encoding="utf-8") as f:
                self._data = json.load(f)
            self._mtime = mtime
            log.info("triggers.json (her)geladen — %d triggers",
                     len(self._data.get("triggers", [])))
            return True
        except Exception as e:
            log.error("Kon triggers.json niet parsen: %s", e)
            return False

    @property
    def settings(self) -> dict:
        return self._data.get("settings", {})

    @property
    def fallback(self) -> dict:
        return self._data.get("fallback", {
            "reaction": "Sorry, dat begreep ik niet.",
            "reaction_short": "?"
        })

    # ---- Matching ------------------------------------------------------

    def match(self, text: str) -> MatchResult:
        # Hot-reload bij elke call
        self.reload(force=False)

        settings = self.settings
        mode = settings.get("keyword_match_mode", "any")
        debounce = float(settings.get("debounce_seconds", 5))
        fuzzy_thr = float(settings.get("fuzzy_threshold", 82))

        norm_text = _normalize(text)
        tokens = set(norm_text.split())
        now = time.time()

        triggers = self._data.get("triggers", [])
        for idx, trig in enumerate(triggers):
            keywords = [_normalize(k) for k in trig.get("keywords", []) if k.strip()]
            if not keywords:
                continue

            matched = self._match_keywords(norm_text, tokens, keywords, mode, fuzzy_thr)
            if not matched:
                continue

            # Debounce
            last = self._last_fire.get(idx, 0.0)
            if now - last < debounce:
                log.info("Trigger %d gedebouncet (%.1fs < %.1fs)",
                         idx, now - last, debounce)
                continue

            self._last_fire[idx] = now
            return MatchResult(
                reaction=trig.get("reaction", ""),
                reaction_short=trig.get("reaction_short", ""),
                matched_keywords=matched,
                trigger_index=idx,
                is_fallback=False,
            )

        fb = self.fallback
        return MatchResult(
            reaction=fb.get("reaction", ""),
            reaction_short=fb.get("reaction_short", ""),
            matched_keywords=[],
            trigger_index=-1,
            is_fallback=True,
        )

    def check_wakeword(self, text: str) -> bool:
        """
        Check if text matches the wakeword. Bypasses debouncing.
        Returns True if wakeword matches, False otherwise.
        """
        self.reload(force=False)
        
        wakeword_config = self._data.get("wakeword", {})
        keywords = wakeword_config.get("keywords", [])
        
        if not keywords:
            log.debug("Geen wakeword geconfigureerd")
            return False
        
        norm_text = _normalize(text)
        tokens = set(norm_text.split())
        fuzzy_thr = float(self.settings.get("fuzzy_threshold", 82))
        
        # Try to match wakeword keywords
        matched = self._match_keywords(norm_text, tokens, 
                                      [_normalize(k) for k in keywords],
                                      "any", fuzzy_thr)
        
        if matched:
            log.info("Wakeword herkend: %s", matched)
            return True
        
        return False

    def get_wakeword_response(self) -> str:
        """
        Get a random wakeword response from the configured list.
        Returns a default if none configured.
        """
        wakeword_config = self._data.get("wakeword", {})
        responses = wakeword_config.get("responses", [])
        
        if responses:
            return random.choice(responses)
        
        return "Ja, ik ben wakker!"

    def get_sleep_response(self) -> str:
        """
        Get a random sleep response from the configured list.
        Returns a default if none configured.
        """
        responses = self._data.get("sleep_responses", [])
        
        if responses:
            return random.choice(responses)
        
        return "Zzzzzzz..."

    def _match_keywords(self, norm_text: str, tokens: set[str],
                        keywords: list[str], mode: str,
                        fuzzy_thr: float) -> list[str]:
        hits: list[str] = []

        for kw in keywords:
            if " " in kw:
                # Phrase: try multiple approaches
                # 1. Exact substring match
                if kw in norm_text:
                    hits.append(kw)
                    continue
                
                # 2. Fuzzy substring match
                score = fuzz.partial_ratio(kw, norm_text)
                if score >= fuzzy_thr:
                    hits.append(kw)
                    continue
                
                # 3. Check if ANY word from the phrase is in the input tokens
                # (e.g., "hoe gaat het" can match if "hoe" is spoken)
                phrase_words = set(kw.split())
                if phrase_words & tokens:  # intersection check
                    hits.append(kw)
                    continue
                
                # 4. Fuzzy check on individual phrase words
                for pw in phrase_words:
                    best = max((fuzz.ratio(pw, t) for t in tokens), default=0)
                    if best >= fuzzy_thr:
                        hits.append(kw)
                        break
            else:
                # Single word: try exact match first, then fuzzy
                if kw in tokens:
                    hits.append(kw)
                else:
                    # Always try fuzzy for single words (case/punctuation insensitive)
                    best = max((fuzz.ratio(kw, t) for t in tokens), default=0)
                    if best >= fuzzy_thr:
                        hits.append(kw)
                    # Also try substring fuzzy match
                    elif fuzz.partial_ratio(kw, norm_text) >= fuzzy_thr:
                        hits.append(kw)

        if not hits:
            return []
        if mode == "all" and len(hits) < len(keywords):
            return []
        return hits
