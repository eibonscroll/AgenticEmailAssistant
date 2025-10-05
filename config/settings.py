# config/settings.py
from __future__ import annotations
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict

PROJECT_ROOT = Path(__file__).resolve().parents[1]  # -> /app
REPO_DEFAULT_PROFILES = PROJECT_ROOT / "memory" / "user_profiles.json"

def _persist_root() -> Path:
    # On HF Spaces, /data is the persistent volume
    return Path(os.getenv("PERSIST_DIR", "/data"))

@dataclass(frozen=True)
class Settings:
    PARSER_MODEL: str = os.getenv("PARSER_MODEL", "gpt-4o-mini")
    INTENT_MODEL: str = os.getenv("INTENT_MODEL", "gpt-4o-mini")
    DRAFT_MODEL:  str = os.getenv("DRAFT_MODEL",  "gpt-4o-mini")
    STYLE_MODEL:  str = os.getenv("STYLE_MODEL",  "gpt-4o-mini")
    REVIEW_MODEL: str = os.getenv("REVIEW_MODEL", "gpt-4o-mini")
    PERS_MODEL:   str = os.getenv("PERS_MODEL",   "gpt-4o-mini")

    THRESHOLDS: Dict[str, int] = None

    # Prefer a persisted copy in /data, but keep a repo default as fallback
    USER_PROFILES_PATH: str = str(Path(os.getenv("USER_PROFILES_PATH", _persist_root() / "user_profiles.json")))
    DEFAULT_PROFILES_PATH: str = str(Path(os.getenv("DEFAULT_PROFILES_PATH", REPO_DEFAULT_PROFILES)))

    def __post_init__(self):
        if self.THRESHOLDS is None:
            object.__setattr__(self, "THRESHOLDS", {"grammar": 75, "tone": 75, "coherence": 75})

SETTINGS = Settings()
