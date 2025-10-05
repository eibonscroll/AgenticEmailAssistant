# src/agents/tone_stylist_agent.py
from __future__ import annotations

import os
from typing import Dict, List, Optional

from openai import OpenAI
from integrations.openai_client import openai_chat, get_client

# Token bank: short, composable directives the LLM will follow.
STYLE_TOKENS: Dict[str, List[str]] = {
    "formal": [
        "[TONE=formal]", "[Diction=professional]", "[Contractions=avoid]",
        "[Politeness=high]", "[Directness=moderate]", "[Length=concise]",
        "[Signoff=Best regards,]"
    ],
    "friendly": [
        "[TONE=friendly]", "[Diction=warm]", "[Contractions=use]",
        "[Jargon=avoid]", "[Length=brief]", "[Signoff=Thanks!]"
    ],
    "assertive": [
        "[TONE=assertive]", "[Directness=high]", "[ModalVerbs=minimize]",
        "[CTA=clear single ask]", "[Length=concise]", "[Signoff=Thank you.]"
    ],
    "empathetic": [
        "[TONE=empathetic]", "[Acknowledge=feelings]", "[Blame=avoid]",
        "[Contractions=use]", "[Length=medium]", "[Signoff=Warm regards,]"
    ],
    "enthusiastic": [
        "[TONE=enthusiastic]", "[Energy=high]", "[Exclamation=moderate]",
        "[Contractions=use]", "[Length=brief]", "[Signoff=Excited to hear back!]"
    ],
    "neutral": [
        "[TONE=neutral]", "[Diction=plain]", "[Length=concise]", "[Signoff=Regards,]"
    ],
    "apologetic": [
        "[TONE=apologetic]", "[Responsibility=appropriate]", "[Remedy=state]",
        "[Length=brief]", "[Signoff=Sincerely,]"
    ],
    "persuasive": [
        "[TONE=persuasive]", "[ValueProps=explicit]", "[CTA=single]",
        "[Objections=preempt]", "[Length=concise]", "[Signoff=Best,]"
    ],
}


class ToneStylistAgent:
    """
    Rewrite base text into a target tone using tokenized prompt directives.
    Returns dict: {"ok": bool, "tone": str, "styled_text": str, "tokens": List[str], "errors": List[str]}
    """

    def __init__(self, model: str = "gpt-4o-mini", temperature: float = 0.3):
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is not set (add it in Settings → Variables and secrets).")
        self.client = OpenAI(api_key=api_key)
        self.model = model
        self.temperature = temperature

    def style(
        self,
        base_text: str,
        tone: str = "neutral",
        constraints: Optional[List[str]] = None,
        persona: Optional[str] = None,
    ) -> Dict:
        tone = (tone or "neutral").lower()
        tokens = STYLE_TOKENS.get(tone, STYLE_TOKENS["neutral"])
        constraints = constraints or []

        system = (
            "You are a precise copy editor that outputs only the final rewritten email.\n"
            "Follow the given token directives literally. Preserve facts; do not invent details.\n"
            "Do not include explanations, markdown, or metadata—return the rewritten text only."
        )

        # Compose a compact “tokenized” recipe the model follows.
        token_plan = " ".join(tokens)
        persona_line = f"[Persona={persona}]" if persona else ""
        constraints_line = "; ".join(constraints) if constraints else "none"

        user = (
            f"{token_plan} {persona_line}\n"
            f"[Constraints={constraints_line}]\n"
            "[KeepSubjectIfPresent=yes] [AvoidOverPoliteness=when assertive]\n"
            "---\n"
            f"Rewrite this:\n{base_text.strip()}"
        )

        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                temperature=self.temperature,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                timeout=45,
            )
            text = (resp.choices[0].message.content or "").strip()
            return {"ok": True, "tone": tone, "styled_text": text, "tokens": tokens, "errors": []}
        except Exception as e:
            return {
                "ok": False,
                "tone": tone,
                "styled_text": "",
                "tokens": tokens,
                "errors": [f"{type(e).__name__}: {e}"],
            }
