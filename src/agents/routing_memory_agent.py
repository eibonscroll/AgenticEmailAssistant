# src/agents/routing_memory_agent.py
from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, List, Optional
from integrations.openai_client import openai_chat, get_client

def _now_ts() -> int:
    return int(time.time())


def _recipient_key(s: Optional[str]) -> str:
    if not s:
        return "unknown"
    return s.strip().lower()


class MemoryStore:
    """
    Minimal JSON-backed store.
    On Hugging Face, enable Persistent Storage and set PERSIST_DIR=/data (optional).
    Falls back to /tmp if not available.
    """
    def __init__(self, base_dir: Optional[str] = None, filename: str = "memory.json") -> None:
        base = base_dir or os.getenv("PERSIST_DIR") or "/data/state"
        if not os.path.isdir(base):
            try:
                os.makedirs(base, exist_ok=True)
            except Exception:
                base = "/tmp/state"
                os.makedirs(base, exist_ok=True)
        self.path = os.path.join(base, filename)

        # initialize file if missing
        if not os.path.exists(self.path):
            self._write({"profiles": {}, "draft_logs": []})

    def _read(self) -> Dict[str, Any]:
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {"profiles": {}, "draft_logs": []}

    def _write(self, data: Dict[str, Any]) -> None:
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    # ---- Public API ----
    def get(self) -> Dict[str, Any]:
        return self._read()

    def get_profile(self, recipient_id: str) -> Dict[str, Any]:
        data = self._read()
        return dict(data.get("profiles", {}).get(recipient_id, {}))

    def merge_profile(self, recipient_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        data = self._read()
        profiles = data.setdefault("profiles", {})
        current = profiles.get(recipient_id, {})
        # shallow merge (prefer new values when present)
        for k, v in (updates or {}).items():
            if v is not None and v != "":
                current[k] = v
        profiles[recipient_id] = current
        self._write(data)
        return current

    def append_draft_log(self, entry: Dict[str, Any], max_keep: int = 500) -> None:
        data = self._read()
        logs = data.setdefault("draft_logs", [])
        logs.append(entry)
        # trim oldest first
        if len(logs) > max_keep:
            logs[:] = logs[-max_keep:]
        self._write(data)

    def recent_logs(self, n: int = 10) -> List[Dict[str, Any]]:
        data = self._read()
        logs = data.get("draft_logs", [])
        return list(reversed(logs[-n:]))


class RoutingMemoryAgent:
    """
    Decides the next step and persists artifacts.

    route() returns:
      {
        "route": "review" | "tone_stylist" | "personalize" | "ready_to_send" | "input_parsing",
        "reason": str,
        "next_steps": [str],  # suggested sequence
        "quality": { "has_review": bool, "scores": {...}, "flags": [...] }
      }

    log_and_route() also logs the draft and optionally merges profile memory.
    """
    def __init__(self, store: Optional[MemoryStore] = None, thresholds: Optional[Dict[str, int]] = None) -> None:
        self.store = store or MemoryStore()
        # simple defaults; tune as you like
        self.thresholds = thresholds or {"grammar": 75, "tone": 75, "coherence": 75}

    def route(
        self,
        stage: str,
        parsed_fields: Optional[Dict[str, Any]] = None,
        intent_detection: Optional[Dict[str, Any]] = None,
        review_result: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        # 1) If parsing failed/unknown intent → go back to parsing.
        pf = parsed_fields or {}
        parsed_valid = bool(pf.get("valid", False))
        pf_intent = (pf.get("fields", {}) or {}).get("intent", "unknown")

        if not parsed_valid or pf_intent == "unknown":
            return {
                "route": "input_parsing",
                "reason": "Parsing invalid or intent unknown.",
                "next_steps": ["input_parsing", "intent_detection"],
                "quality": {"has_review": False, "scores": {}, "flags": []},
            }

        # 2) If we have a review, check thresholds/flags.
        if review_result:
            scores = (review_result.get("scores") or {})
            flags = review_result.get("flags") or []
            g = int(scores.get("grammar", 0))
            t = int(scores.get("tone", 0))
            c = int(scores.get("coherence", 0))
            th = self.thresholds

            if "tone_mismatch" in flags or t < th["tone"]:
                return {
                    "route": "tone_stylist",
                    "reason": "Tone is below target or mismatched.",
                    "next_steps": ["tone_stylist", "review"],
                    "quality": {"has_review": True, "scores": scores, "flags": flags},
                }

            if "ambiguous_CTA" in flags or g < th["grammar"] or c < th["coherence"]:
                return {
                    "route": "review",
                    "reason": "Clarity/grammar/CTA need work.",
                    "next_steps": ["review"],
                    "quality": {"has_review": True, "scores": scores, "flags": flags},
                }

            # Good to go
            return {
                "route": "personalize",
                "reason": "Meets quality thresholds. Personalize before sending.",
                "next_steps": ["personalization", "final_review"],
                "quality": {"has_review": True, "scores": scores, "flags": flags},
            }

        # 3) No review yet → route based on stage.
        if stage in ("draft",):
            return {
                "route": "tone_stylist",
                "reason": "New draft: style tone then review.",
                "next_steps": ["tone_stylist", "review"],
                "quality": {"has_review": False, "scores": {}, "flags": []},
            }
        if stage in ("styled",):
            return {
                "route": "review",
                "reason": "Styled but not reviewed.",
                "next_steps": ["review"],
                "quality": {"has_review": False, "scores": {}, "flags": []},
            }
        if stage in ("personalized",):
            return {
                "route": "review",
                "reason": "Run a final review pass after personalization.",
                "next_steps": ["review"],
                "quality": {"has_review": False, "scores": {}, "flags": []},
            }

        # default
        return {
            "route": "review",
            "reason": "Default path: review next.",
            "next_steps": ["review"],
            "quality": {"has_review": False, "scores": {}, "flags": []},
        }

    def log_and_route(
        self,
        text: str,
        subject: Optional[str] = "",
        stage: str = "draft",
        recipient: Optional[str] = None,
        parsed_fields: Optional[Dict[str, Any]] = None,
        intent_detection: Optional[Dict[str, Any]] = None,
        review_result: Optional[Dict[str, Any]] = None,
        profile_updates: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        recip_key = _recipient_key(recipient)

        # Merge profile memory (if provided)
        updated_profile = None
        if profile_updates:
            updated_profile = self.store.merge_profile(recip_key, profile_updates)

        # Draft log
        entry = {
            "ts": _now_ts(),
            "stage": stage,
            "recipient": recip_key,
            "subject": subject or "",
            "chars": len(text or ""),
            "intent_guess": (intent_detection or {}).get("label"),
            "parsed": (parsed_fields or {}).get("fields", {}),
        }
        self.store.append_draft_log(entry)

        # Decide next step
        decision = self.route(
            stage=stage,
            parsed_fields=parsed_fields,
            intent_detection=intent_detection,
            review_result=review_result,
        )
        decision.update({
            "logged": True,
            "profile_updated": bool(updated_profile),
            "profile": updated_profile or {},
            "recent_logs": self.store.recent_logs(5),
        })
        return decision
