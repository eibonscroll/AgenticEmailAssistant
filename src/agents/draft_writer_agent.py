# src/agents/draft_writer_agent.py
from __future__ import annotations
from typing import Any, Dict, List, Optional
import re
from integrations.openai_client import openai_chat, get_client

from config.settings import SETTINGS

class DraftWriterAgent:
    def __init__(self, model: str = None):
        self.model = model or SETTINGS.DRAFT_MODEL

    def write(
        self,
        purpose: str,
        intent: Optional[str],
        tone: str,
        recipient: Optional[str],
        recipient_name: Optional[str],
        constraints: List[str],
        bullets: bool,
        length: str,
        include_subject: bool,
        sender_name: str,
        signoff: str,
    ) -> Dict[str, Any]:
        constraint_text = "; ".join(constraints) if constraints else "no hard constraints"

        system = (
            "You are an assistant that drafts concise, specific emails.\n"
            "Rules:\n"
            f"- Avoid boilerplate/stock phrases: {', '.join(SETTINGS.BANNED_TEMPLATE_PHRASES)}.\n"
            "- Prefer direct, concrete language and a specific CTA with a time window.\n"
            "- Keep greetings short (use the provided recipient_name if present).\n"
            "- Always end with the provided signoff and sender_name exactly as given.\n"
        )

        user = (
            f"Goal: {purpose}\n"
            f"Intent: {intent or 'unspecified'}\n"
            f"Tone: {tone}\n"
            f"Length: {length}\n"
            f"Constraints: {constraint_text}\n"
            f"Recipient: {recipient or ''}\n"
            f"Recipient first name (preferred for greeting): {recipient_name or ''}\n"
            f"Signoff: {signoff}\n"
            f"Sender name: {sender_name}\n"
            "Return JSON with keys: subject, body.\n"
            "Subject should be concrete. Body should:\n"
            "- Start with 'Hi <FirstName>,' when recipient_name is provided, else 'Hi,'.\n"
            "- Present the ask in the first sentence without throat-clearing.\n"
            "- Include a specific time suggestion and a fallback.\n"
            "- End with signoff + sender_name.\n"
        )

        resp = openai_chat(self.model, system, user, json_mode=True)
        subject = (resp.get("subject") or "").strip()
        body = (resp.get("body") or "").strip()

        # Post-fix: no placeholders, enforce signoff + name
        body = re.sub(r"\[\s*(?:your\s+name|name)\s*\]", sender_name, body, flags=re.I)
        if sender_name not in body:
            # ensure signoff block exists at the end
            if not body.endswith("\n"):
                body += "\n"
            body += f"\n{signoff}\n{sender_name}"

        return {"ok": True, "subject": subject, "body": body}
