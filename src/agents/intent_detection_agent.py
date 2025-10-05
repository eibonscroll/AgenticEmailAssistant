# src/agents/intent_detection_agent.py
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Optional

from openai import OpenAI
from integrations.openai_client import openai_chat, get_client

_ALLOWED = [
    "outreach",         # first contact / intro / networking / sales
    "follow_up",        # checking in / bump
    "apology",          # sorry / regret
    "info_update",      # FYI / status / announcement
    "scheduling",       # propose/confirm meeting/call
    "reminder",         # nudge before deadline/meeting
    "thank_you",        # appreciation / gratitude
    "escalation",       # raise priority/concern
    "complaint",        # issue / dissatisfaction
    "announcement",     # broadcast / launch / policy change
    "networking",       # connect / referral
    "sales_pitch",      # pitch / offer / promo
    "hiring",           # recruiting / job-related outreach
    "support_request",  # ask for help / ticket
    "unsubscribe",      # opt-out
    "other",
]


class IntentDetectionAgent:
    """
    Classifies the primary intent of a user prompt into a controlled label set.
    Returns:
      {
        "valid": bool,
        "label": str,          # one of _ALLOWED
        "confidence": float,   # 0..1 (LLM self-estimate)
        "rationale": str,      # brief why
        "errors": List[str]
      }
    """

    def __init__(self, model: str = "gpt-4o-mini", temperature: float = 0.0):
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is not set (add in Settings → Variables and secrets).")
        self.client = OpenAI(api_key=api_key)
        self.model = model
        self.temperature = temperature

    # very light heuristic fallback if LLM is unavailable
    @staticmethod
    def _heuristic(prompt: str) -> str:
        p = prompt.lower()
        if re.search(r"\bsorry\b|\bapolog", p): return "apology"
        if "follow up" in p or "following up" in p or "just checking" in p: return "follow_up"
        if re.search(r"\b(meet|meeting|schedule|call|calendar|availability)\b", p): return "scheduling"
        if re.search(r"\bfyi\b|\bupdate\b|\bstatus\b|\bannounce", p): return "info_update"
        if "thank" in p: return "thank_you"
        if re.search(r"\bcomplain|\bissue|\bnot working|\bproblem", p): return "complaint"
        if "unsubscribe" in p or "opt out" in p: return "unsubscribe"
        if re.search(r"\bconnect|\bintroduc|\breach out|\bnetwork", p): return "networking"
        if re.search(r"\bjob|\bhiring|\brecruit", p): return "hiring"
        if re.search(r"\boffer|\bpromo|\bsale|\bpitch", p): return "sales_pitch"
        if re.search(r"\bremind|\breminder", p): return "reminder"
        return "outreach" if re.search(r"\bhello|\bhi\b|\bdear\b", p) else "other"

    def classify(self, prompt: str, context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        # context can include fields from the input parsing agent (intent guess, constraints, etc.)
        sys = (
            "You are a strict JSON classifier for email intent. "
            "Choose the SINGLE best label from the allowed list. "
            "Respond ONLY with a JSON object: {\"label\": str, \"confidence\": float, \"rationale\": str}."
        )
        allowed = ", ".join(_ALLOWED for _ALLOWED in _ALLOWED)  # render list to text

        user = f"""
Allowed labels: {json.dumps(_ALLOWED)}
Pick ONE that best represents the user's intent.

User prompt:
\"\"\"{prompt.strip()}\"\"\"

Context (optional):
{json.dumps(context or {}, ensure_ascii=False)}
"""

        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                temperature=self.temperature,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": sys},
                    {"role": "user", "content": user},
                ],
                timeout=30,
            )
            raw = resp.choices[0].message.content or "{}"
            data = json.loads(raw)
            label = str(data.get("label", "other")).strip().lower()
            if label not in _ALLOWED:
                label = "other"
            conf = float(data.get("confidence", 0.5))
            rationale = str(data.get("rationale", "")).strip()
            return {"valid": True, "label": label, "confidence": conf, "rationale": rationale, "errors": []}
        except Exception as e:
            # heuristic fallback
            label = self._heuristic(prompt)
            return {
                "valid": True,
                "label": label,
                "confidence": 0.35,  # heuristic confidence
                "rationale": "Heuristic fallback (LLM unavailable).",
                "errors": [f"LLM classify failed: {type(e).__name__}: {e}"],
            }
