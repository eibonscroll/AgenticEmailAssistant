# src/agents/input_parsing_agent.py
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Optional

from openai import OpenAI
from integrations.openai_client import openai_chat, get_client

class InputParsingAgent:
    """
    Validates a free-form prompt and extracts:
      - intent (e.g., 'write_email', 'reply', 'summarize', 'unknown')
      - recipient (email address, @handle, or name if given)
      - tone (e.g., 'formal', 'casual', 'friendly', 'persuasive', 'neutral')
      - constraints (list of short strings: deadlines, word caps, must-include items, etc.)

    Returns a dict:
    {
      "valid": bool,
      "fields": {"intent": str, "recipient": Optional[str], "tone": str, "constraints": List[str]},
      "errors": List[str]
    }
    """

    def __init__(self, model: str = "gpt-4o-mini", temperature: float = 0.0):
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError(
                "OPENAI_API_KEY is not set. Add it in your Space: Settings → Variables and secrets."
            )
        self.client = OpenAI(api_key=api_key)
        self.model = model
        self.temperature = temperature

    @staticmethod
    def _basic_validate(prompt: str) -> List[str]:
        errors: List[str] = []
        if not prompt or not prompt.strip():
            errors.append("Prompt is empty.")
        if prompt and len(prompt.strip()) < 12:
            errors.append("Prompt is too short to infer intent. Add more detail.")
        return errors

    @staticmethod
    def _guess_recipient_heuristic(text: str) -> Optional[str]:
        # quick heuristic if model fails to provide a recipient
        email_match = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text)
        if email_match:
            return email_match.group(0)
        handle_match = re.search(r"@\w{2,}", text)
        if handle_match:
            return handle_match.group(0)
        return None

    def parse(self, prompt: str) -> Dict[str, Any]:
        errors = self._basic_validate(prompt)
        if errors:
            return {
                "valid": False,
                "fields": {"intent": "unknown", "recipient": None, "tone": "neutral", "constraints": []},
                "errors": errors,
            }

        # Ask the model for a strict JSON object (no prose).
        system = (
            "You are a strict JSON emitter. Output ONLY valid JSON that conforms to the schema. "
            "No markdown, no explanations."
        )
        user = f"""
Extract the following from the user's prompt:

- intent: one of ["write_email","reply","summarize","follow_up","unknown"]
- recipient: best-guess single string (email, @handle, or name) or null if not specified
- tone: one of ["formal","casual","friendly","persuasive","neutral"]
- constraints: array of short strings (e.g., "≤150 words", "include CTA", "send by Friday 5pm MT")

Return a JSON object with keys: intent, recipient, tone, constraints.
User prompt:
\"\"\"{prompt.strip()}\"\"\"
"""

        try:
            # Use Chat Completions with JSON mode for broad compatibility.
            # (If you prefer Responses API w/ json_schema, you can swap it in later.)
            resp = self.client.chat.completions.create(
                model=self.model,
                temperature=self.temperature,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                timeout=30,
            )
            raw = resp.choices[0].message.content or "{}"
            data = json.loads(raw)
        except Exception as e:
            return {
                "valid": False,
                "fields": {"intent": "unknown", "recipient": None, "tone": "neutral", "constraints": []},
                "errors": [f"LLM parse failed: {type(e).__name__}: {e}"],
            }

        # Normalize & fill gaps
        intent = str(data.get("intent", "unknown")).strip().lower()
        if intent not in {"write_email", "reply", "summarize", "follow_up", "unknown"}:
            intent = "unknown"

        tone = str(data.get("tone", "neutral")).strip().lower()
        if tone not in {"formal", "casual", "friendly", "persuasive", "neutral"}:
            tone = "neutral"

        recipient = data.get("recipient")
        if not recipient:
            recipient = self._guess_recipient_heuristic(prompt)

        constraints = data.get("constraints") or []
        if not isinstance(constraints, list):
            constraints = [str(constraints)]

        final_errors: List[str] = []
        if intent == "unknown":
            final_errors.append("Unable to infer intent.")
        # Mark valid if we understood at least intent or recipient
        valid = intent != "unknown" or bool(recipient)

        return {
            "valid": bool(valid),
            "fields": {
                "intent": intent,
                "recipient": recipient,
                "tone": tone,
                "constraints": [str(c).strip() for c in constraints if str(c).strip()],
            },
            "errors": final_errors,
        }
