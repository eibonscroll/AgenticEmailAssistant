# src/agents/draft_writer_agent.py
from __future__ import annotations
from typing import Any, Dict, List, Optional, Tuple
import json
import re

from integrations.openai_client import openai_chat

_JSON_SCHEMA = """
You are an assistant that writes concise, well-structured email drafts.

Return ONLY a JSON object with this schema:
{
  "ok": true,
  "subject": "string (omit or empty if not requested)",
  "body": "string (plain text email body, no markdown fences)",
  "outline": ["array of short bullet strings"],
  "errors": ["array of strings, empty when ok"]
}

Rules:
- No preface, no extra text, only the JSON object.
- Respect given constraints (length, CTA clarity, etc.).
- Avoid boilerplate like "I hope this message finds you well".
- Do NOT include placeholders like "[Your Name]". If a sender name is provided, use it; otherwise, omit closing signature.
"""

def _coerce_json(obj: Any) -> Dict[str, Any]:
    """Accept (text, meta) tuple, raw text, or dict and return a dict."""
    # unwrap tuple from openai_chat
    if isinstance(obj, tuple) and len(obj) >= 1:
        obj = obj[0]

    if isinstance(obj, dict):
        return obj

    if isinstance(obj, str):
        s = obj.strip()
        # Some models may wrap in code fences — strip them.
        if s.startswith("```"):
            s = re.sub(r"^```(?:json)?\s*", "", s)
            s = re.sub(r"\s*```$", "", s)
        try:
            return json.loads(s)
        except Exception:
            return {"ok": False, "errors": ["LLM returned non-JSON payload"], "raw": s}

    return {"ok": False, "errors": [f"Unsupported response type: {type(obj)}"]}


def _strip_subject_prefix(text: str) -> str:
    return re.sub(r"^\s*Subject:\s*", "", text or "", flags=re.I)


def _apply_placeholders(body: str, sender_name: Optional[str], signoff: Optional[str]) -> str:
    if not body:
        return body
    # Replace common placeholders
    body = re.sub(r"\[\s*(?:your\s+name|name)\s*\]", sender_name or " ", body, flags=re.I)
    # Remove any double spaces left by placeholder removal
    body = re.sub(r"[ \t]{2,}", " ", body)
    # If signoff is provided and not already present, add it neatly
    if signoff and sender_name:
        # If body already ends with sender name/signoff, don't duplicate
        tail = f"{signoff}\n{sender_name}".strip()
        if tail.lower() not in body.strip().lower():
            if not body.endswith("\n"):
                body += "\n"
            body += f"\n{signoff}\n{sender_name}"
    return body


class DraftWriterAgent:
    def __init__(self, model: str = "gpt-4o-mini"):
        self.model = model
        self.client = None  # optional; your wrapper uses get_client() internally

    def write(
        self,
        *,
        purpose: str,
        intent: Optional[str],
        tone: str,
        recipient: Optional[str],
        constraints: List[str],
        bullets: bool,
        length: str,
        include_subject: bool = True,
        sender_name: Optional[str] = None,
        signoff: Optional[str] = None,
    ) -> Dict[str, Any]:
        # Compose messages
        system = {"role": "system", "content": _JSON_SCHEMA}
        wants_bullets = "yes" if bullets else "no"
        user_parts = [
            f"Purpose: {purpose}",
            f"Intent: {intent or 'unknown'}",
            f"Desired tone: {tone}",
            f"Recipient: {recipient or 'unknown'}",
            f"Include subject: {include_subject}",
            f"Length: {length}",
            f"Bullet points: {wants_bullets}",
            f"Constraints:\n- " + "\n- ".join(constraints) if constraints else "Constraints: (none)",
        ]
        if sender_name:
            user_parts.append(f"Sender name: {sender_name}")
        if signoff:
            user_parts.append(f"Signoff: {signoff}")

        user = {"role": "user", "content": "\n".join(user_parts)}

        # Call model (supports both call styles)
        raw = openai_chat(self.model, system, user, json_mode=True)

        data = _coerce_json(raw)

        ok = bool(data.get("ok", True))
        subject = _strip_subject_prefix((data.get("subject") or "").strip())
        body = (data.get("body") or "").strip()

        # Post-process placeholders & signoff
        body = _apply_placeholders(body, sender_name=sender_name, signoff=signoff)

        # If model forgot subject but include_subject=True, create a reasonable fallback
        if include_subject and not subject:
            # crude subject heuristic from purpose
            subject = purpose.split("\n", 1)[0].strip()
            subject = re.sub(r"^\s*(write|draft|create)\s*(an?\s*)?email\s*(about|to)?\s*[:\-]*\s*", "", subject, flags=re.I)
            subject = subject or "Quick sync"

        # If include_subject=False, blank it out even if model returned one
        if not include_subject:
            subject = ""

        # Best-effort outline
        outline = data.get("outline") or []

        resp: Dict[str, Any] = {
            "ok": ok and bool(body.strip()),
            "subject": subject,
            "body": body,
            "outline": outline,
            "errors": [] if ok else (data.get("errors") or ["draft not ok"]),
        }
        if not resp["ok"]:
            # Preserve raw for debugging
            resp["raw"] = data
        return resp
