# config/settings.py
from __future__ import annotations
import os
from dataclasses import dataclass
from typing import Dict

def _data_root() -> str:
    return os.getenv("DATA_DIR", "data")

def _memory_root() -> str:
    # On HF Spaces, set PERSIST_DIR=/data to persist across restarts
    return os.getenv("PERSIST_DIR", "memory")

@dataclass(frozen=True)
class Settings:
    # Models per stage (override with ENV if desired)
    PARSER_MODEL: str = os.getenv("PARSER_MODEL", "gpt-4o-mini")
    INTENT_MODEL: str = os.getenv("INTENT_MODEL", "gpt-4o-mini")
    DRAFT_MODEL: str = os.getenv("DRAFT_MODEL", "gpt-4o-mini")
    STYLE_MODEL: str = os.getenv("STYLE_MODEL", "gpt-4o-mini")
    REVIEW_MODEL: str = os.getenv("REVIEW_MODEL", "gpt-4o-mini")
    PERS_MODEL: str   = os.getenv("PERS_MODEL", "gpt-4o-mini")

    # Quality thresholds
    THRESHOLDS: Dict[str, int] = None

    # Paths
    USER_PROFILES_PATH: str = os.path.join(_memory_root(), "user_profiles.json")
    TONE_TOKENS_PATH: str = os.path.join(_data_root(), "tonesamples", "tokens.json")

    def __post_init__(self):
        if self.THRESHOLDS is None:
            object.__setattr__(self, "THRESHOLDS", {"grammar": 75, "tone": 75, "coherence": 75})

SETTINGS = Settings()
