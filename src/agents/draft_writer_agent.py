# src/agents/draft_writer_agent.py
from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

from openai import OpenAI


class DraftWriterAgent:
    """
    Generates a clear, well-structured email draft from high-level inputs.
    Returns:
      {
        "ok": bool,
        "subject": str,
        "body": str,
        "outline": List[str],
        "errors": List[str]
      }
    """

    def __init__(self, model: str = "gpt-4o-mini", temperature: float = 0.2):
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is not set (add it in Settings → Variables and secrets).")
        self.client = OpenAI(api_key=api_key)
        self.model = model
        self.temperature = temperature

    def write(
        self,
        purpose: str,                          # the user's free-form prompt / goal
        intent: Optional[str] = None,          # outreach, follow_up, apology, info_update, scheduling, etc.
        tone: str = "neutral",                 # desired tone label (can be refined later by ToneStylistAgent)
        recipient: Optional[str] = None,       # email / handle / name if known
        constraints: Optional[List[str]] = None,
        bullets: bool = False,                 # use bulleted key points vs paragraphs
        length: str = "medium",                # "short" (~60-120w), "medium" (~120-200w), "long" (~200-300w)
        include_subject: bool = True,
        sender_name: Optional[str] = None,
    ) -> Dict[str, Any]:

        constraints = constraints or []
        # Guardrails + compact spec for structure
        system = (
            "You are a meticulous email drafting assistant. "
            "Produce clear structure, plain language, one main CTA, and concrete next steps. "
            "Do NOT invent facts. Keep it professional and readable."
        )

        # token-like directives the model must follow
        tokens = [
            f"[Tone={tone}]",
            f"[Intent={intent or 'auto'}]",
            f"[Length={length}]",
            "[Sections=Greeting|Purpose|KeyPoints|CTA|Signoff]",
            "[CTA=single, explicit, actionable]",
            "[Paragraphs=short]",
            "[Jargon=avoid]",
            "[Subject=include]" if include_subject else "[Subject=omit]",
            "[Bullets=yes]" if bullets else "[Bullets=no]",
        ]

        # Build the user message
        user = {
            "purpose": purpose.strip(),
            "recipient": recipient or None,
            "sender_name": sender_name or None,
            "constraints": constraints,
            "directives": " ".join(tokens),
            "output_format": {
                "subject": "string (omit or empty if Subject=omit)",
                "body": "string with the final email text, ready to send",
                "outline": "array of section headings (optional, for debugging)"
            }
        }

        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                temperature=self.temperature,
                response_format={"type": "json_object"},
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You must output ONLY valid JSON with keys: subject, body, outline.\n"
                            "Body must be the final email text. If subject is omitted, return subject as ''."
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            "Draft a professional email based on this spec. "
                            "Choose the best structure for the given Intent and Constraints.\n"
                            + json.dumps(user, ensure_ascii=False)
                        ),
                    },
                ],
                timeout=60,
            )
            raw = resp.choices[0].message.content or "{}"
            data = json.loads(raw)
            subject = (data.get("subject") or "").strip()
            body = (data.get("body") or "").strip()
            outline = data.get("outline") or []

            # Minimal sanity checks
            if not body:
                raise ValueError("Model returned empty body.")

            return {
                "ok": True,
                "subject": subject,
                "body": body,
                "outline": outline if isinstance(outline, list) else [],
                "errors": [],
            }

        except Exception as e:
            return {
                "ok": False,
                "subject": "",
                "body": "",
                "outline": [],
                "errors": [f"{type(e).__name__}: {e}"],
            }
