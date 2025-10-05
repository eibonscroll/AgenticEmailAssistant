# src/agents/personalization_agent.py
from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

from openai import OpenAI
from integrations.openai_client import openai_chat, get_client

# Safe, common profile fields you might pass from your app or storage
SAFE_PROFILE_KEYS = {
    "recipient_name", "recipient_first_name", "recipient_role", "recipient_company",
    "relationship", "last_interaction", "sender_name", "sender_role", "sender_company",
    "location", "time_zone", "pref_greeting", "pref_signoff", "interests",
    "account_tier", "deal_stage", "ticket_id", "project", "deadline"
}

class PersonalizationAgent:
    """
    Injects user profile data and prior message context into an email draft.
    Uses only provided facts (no hallucinations). Light grammar clean-up allowed.

    Returns:
      {
        "ok": bool,
        "personalized_text": str,
        "used_profile_fields": [str],
        "referenced_messages": [str],  # brief references incorporated
        "warnings": [str],
        "errors": [str]
      }
    """

    def __init__(self, model: str = "gpt-4o-mini", temperature: float = 0.2):
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is not set (add it in Settings → Variables and secrets).")
        self.client = OpenAI(api_key=api_key)
        self.model = model
        self.temperature = temperature

    def personalize(
        self,
        base_text: str,
        profile: Optional[Dict[str, Any]] = None,
        prior_messages: Optional[List[Dict[str, Any]]] = None,
        depth: str = "light",         # "light" | "medium" | "deep"
        constraints: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        profile = profile or {}
        prior_messages = prior_messages or []
        constraints = constraints or []

        # Trim profile to common / simple JSON-able fields to keep prompt lean
        trimmed_profile: Dict[str, Any] = {}
        for k, v in profile.items():
            if k in SAFE_PROFILE_KEYS or isinstance(v, (str, int, float)):
                trimmed_profile[k] = v

        # Guardrails and output contract
        system = (
            "You are an email personalization assistant. "
            "Personalize the provided email using ONLY the given PROFILE and PRIOR_MESSAGES. "
            "Do NOT invent facts. If a detail is missing, omit it. "
            "Preserve the original intent and structure, and keep edits minimal unless depth='deep'. "
            "Return ONLY valid JSON with keys: "
            "personalized_text, used_profile_fields[], referenced_messages[], warnings[]."
        )

        # Compose a compact spec to steer editing intensity
        depth_rules = {
            "light":  "Minor tweaks (greeting, sign-off, 1-2 tailored references). Keep length similar.",
            "medium": "Add brief, concrete callbacks to relevant prior messages or preferences. Keep structure.",
            "deep":   "Restructure paragraphs if needed for clarity and flow; integrate multiple personalized details."
        }
        depth_directive = depth_rules.get(depth.lower(), depth_rules["light"])

        user_payload = {
            "depth": depth.lower(),
            "depth_directive": depth_directive,
            "constraints": constraints,
            "profile": trimmed_profile,
            "prior_messages": prior_messages,
            "base_text": base_text,
            "style_rules": [
                "No hallucinations. Use only provided facts.",
                "No sensitive data unless present in profile.",
                "Keep one main CTA, clear and courteous.",
                "Maintain professional tone unless profile implies otherwise (e.g., pref_greeting)."
            ],
            "output_format": {
                "personalized_text": "string",
                "used_profile_fields": ["string"],
                "referenced_messages": ["string"],
                "warnings": ["string"]
            }
        }

        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                temperature=self.temperature,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
                ],
                timeout=60,
            )
            raw = resp.choices[0].message.content or "{}"
            data = json.loads(raw)

            personalized_text = (data.get("personalized_text") or "").strip()
            used_fields = [str(x) for x in (data.get("used_profile_fields") or [])]
            refs = [str(x) for x in (data.get("referenced_messages") or [])]
            warnings = [str(x) for x in (data.get("warnings") or [])]

            if not personalized_text:
                raise ValueError("Model returned empty personalized_text.")

            return {
                "ok": True,
                "personalized_text": personalized_text,
                "used_profile_fields": used_fields[:20],
                "referenced_messages": refs[:20],
                "warnings": warnings[:10],
                "errors": [],
            }

        except Exception as e:
            # Fallback: return original text with a warning
            return {
                "ok": True,
                "personalized_text": base_text,
                "used_profile_fields": [],
                "referenced_messages": [],
                "warnings": ["LLM unavailable; returning original text."],
                "errors": [f"{type(e).__name__}: {e}"],
            }
