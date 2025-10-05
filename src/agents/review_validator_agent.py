# src/agents/review_validator_agent.py
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Optional

from openai import OpenAI


_ALLOWED_TONES = [
    "neutral", "formal", "friendly", "assertive",
    "empathetic", "enthusiastic", "apologetic", "persuasive"
]

class ReviewValidatorAgent:
    """
    Reviews email text for grammar, tone alignment, and contextual coherence.
    Returns:
      {
        "ok": bool,
        "scores": { "grammar": int, "tone": int, "coherence": int },  # 0..100
        "flags": [str],              # e.g. ["too_long", "tone_mismatch"]
        "issues": [str],             # brief issue statements
        "suggestions": [str],        # actionable improvements
        "revised_text": str,         # optional lightly revised version
        "errors": [str]
      }
    """

    def __init__(self, model: str = "gpt-4o-mini", temperature: float = 0.0):
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is not set (add it in Settings → Variables and secrets).")
        self.client = OpenAI(api_key=api_key)
        self.model = model
        self.temperature = temperature

    def review(
        self,
        text: str,
        expected_tone: str = "neutral",
        recipient: Optional[str] = None,
        constraints: Optional[List[str]] = None,
        context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        expected_tone = (expected_tone or "neutral").lower()
        if expected_tone not in _ALLOWED_TONES:
            expected_tone = "neutral"
        constraints = constraints or []
        context = context or {}

        system = (
            "You are a senior writing QA assistant. Analyze the provided email text. "
            "Rate GRAMMAR, TONE ALIGNMENT (vs expected tone), and CONTEXTUAL COHERENCE on a 0-100 scale. "
            "Identify specific issues and suggest concise, actionable fixes. "
            "Return ONLY valid JSON with keys: scores{grammar,tone,coherence}, flags[], issues[], suggestions[], revised_text."
        )

        user_payload = {
            "expected_tone": expected_tone,
            "recipient": recipient,
            "constraints": constraints,
            "context": context,
            "text": text,
            "flags_reference": [
                "too_long", "too_vague", "tone_mismatch", "ambiguous_CTA", "jargon_heavy",
                "offensive_language", "privacy_risk", "formatting_issues"
            ],
            "instructions": [
                "Prefer minimal edits; keep author’s intent.",
                "If text is near-perfect, revised_text may equal the input.",
                "If the CTA is missing/unclear, flag 'ambiguous_CTA' and suggest one."
            ],
            "output_format": {
                "scores": {"grammar": "int", "tone": "int", "coherence": "int"},
                "flags": ["string"],
                "issues": ["string"],
                "suggestions": ["string"],
                "revised_text": "string"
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

            # Normalize & sanity
            scores = data.get("scores") or {}
            grammar = int(scores.get("grammar", 70))
            tone = int(scores.get("tone", 70))
            coherence = int(scores.get("coherence", 70))
            flags = [str(f) for f in (data.get("flags") or [])][:12]
            issues = [str(i) for i in (data.get("issues") or [])][:12]
            suggestions = [str(s) for s in (data.get("suggestions") or [])][:12]
            revised_text = str(data.get("revised_text") or "").strip() or text

            return {
                "ok": True,
                "scores": {"grammar": grammar, "tone": tone, "coherence": coherence},
                "flags": flags,
                "issues": issues,
                "suggestions": suggestions,
                "revised_text": revised_text,
                "errors": [],
            }

        except Exception as e:
            # Lightweight fallback heuristics
            txt = text or ""
            words = len(re.findall(r"\w+", txt))
            flags = []
            if words > 300: flags.append("too_long")
            if not re.search(r"\b(reply|respond|schedule|call|meet|let me know)\b", txt, re.I):
                flags.append("ambiguous_CTA")
            # crude tone mismatch if expected is formal and we see many contractions/slang
            if expected_tone == "formal" and re.search(r"\b(can't|won't|it's|gonna|kinda|sorta)\b", txt, re.I):
                flags.append("tone_mismatch")

            return {
                "ok": True,
                "scores": {"grammar": 70, "tone": 65 if "tone_mismatch" in flags else 75, "coherence": 70},
                "flags": flags,
                "issues": ["LLM unavailable; heuristic evaluation only."],
                "suggestions": ["Tighten length if long.", "Add a clear single CTA.", "Adjust tone to match target."],
                "revised_text": txt,
                "errors": [f"{type(e).__name__}: {e}"],
            }
