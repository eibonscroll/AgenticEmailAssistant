# config/settings.py
from __future__ import annotations
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict

@dataclass(frozen=True)
class Settings:
    # Models
    PARSER_MODEL: str  = os.getenv("PARSER_MODEL", "gpt-4o-mini")
    INTENT_MODEL: str  = os.getenv("INTENT_MODEL", "gpt-4o-mini")
    DRAFT_MODEL:  str  = os.getenv("DRAFT_MODEL",  "gpt-4o-mini")
    STYLE_MODEL:  str  = os.getenv("STYLE_MODEL",  "gpt-4o-mini")
    REVIEW_MODEL: str  = os.getenv("REVIEW_MODEL", "gpt-4o-mini")
    PERS_MODEL:   str  = os.getenv("PERS_MODEL",   "gpt-4o-mini")

    # Quality thresholds (grammar/tone/coherence)
    THRESHOLDS: Dict[str, int] = None

    # Writable (ephemeral) storage root — you decided not to use /data
    PERSIST_DIR: str = os.getenv("PERSIST_DIR", str(HOME / ".appdata"))

    # Profiles
    USER_PROFILES_PATH: str      = ""  # set in __post_init__
    DEFAULT_PROFILES_PATH: str   = str(PROJECT_ROOT / "memory" / "user_profiles.json")

    # Tone tokens (runtime-writable) + default samples (read-only)
    TONE_TOKENS_PATH: str        = ""  # set in __post_init__
    DEFAULT_TONE_SAMPLES_DIR: str = str(PROJECT_ROOT / "data" / "tonesamples")
    DEFAULT_TONE_TOKENS_PATH: str = str(PROJECT_ROOT / "data" / "tonesamples" / "tokens.json")

    PROJECT_ROOT = Path(__file__).resolve().parents[1]   # -> /app
    HOME         = Path(os.getenv("HOME", "/home/appuser"))
    DEFAULT_SIGNOFF: str = os.getenv("DEFAULT_SIGNOFF", "Best regards,")
    DEFAULT_SENDER_NAME: str = os.getenv("DEFAULT_SENDER_NAME", "Mike Purvis")
    
    # Light “anti-template” guardrails
    BANNED_TEMPLATE_PHRASES: tuple = (
        "I hope this message finds you well",
        "I would like to",
        "Looking forward to your response",
        "This email is to",
        "I'm reaching out to",
    )

    def __post_init__(self):
        # Fill defaults that can’t be dataclass-defaulted directly
        if self.THRESHOLDS is None:
            object.__setattr__(self, "THRESHOLDS", {"grammar": 75, "tone": 75, "coherence": 75})

        persist = Path(self.PERSIST_DIR)
        object.__setattr__(self, "USER_PROFILES_PATH", str(persist / "user_profiles.json"))
        object.__setattr__(self, "TONE_TOKENS_PATH",   str(persist / "tone_tokens.json"))

SETTINGS = Settings()
