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
    if isinstance(obj, tuple) and len(obj) >= 1:
        obj = obj[0]
    if isinstance(obj, dict):
        return obj
    if isinstance(obj, str):
        s = obj.strip()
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
    body = re.sub(r"\[\s*(?:your\s+name|name)\s*\]", sender_name or " ", body, flags=re.I)
    body = re.sub(r"[ \t]{2,}", " ", body)
    if signoff and sender_name:
        tail = f"{signoff}\n{sender_name}".strip()
        if tail.lower() not in body.strip().lower():
            if not body.endswith("\n"):
                body += "\n"
            body += f"\n{signoff}\n{sender_name}"
    return body

def _first_name_from_recipient(rec: Optional[str]) -> Optional[str]:
    if not rec:
        return None
    r = rec.strip()
    if not r:
        return None
    # email form
    if "@" in r and not any(c.isspace() for c in r):
        local = r.split("@", 1)[0]
        parts = [p for p in re.split(r"[._\-+]+", local) if p]
        return parts[0].title() if parts else None
    # free-text name
    parts = [p for p in re.split(r"\s+", r) if p]
    return parts[0].title() if parts else None

class DraftWriterAgent:
    def __init__(self, model: str = "gpt-4o-mini"):
        self.model = model
        self.client = None  # optional; wrapper uses get_client() internally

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
        recipient_name: Optional[str] = None,  # <— NEW
        **_: Any,  # <— absorb extra kwargs safely
    ) -> Dict[str, Any]:
        greet_name = recipient_name or _first_name_from_recipient(recipient)

        system = {"role": "system", "content": _JSON_SCHEMA}
        wants_bullets = "yes" if bullets else "no"
        user_parts = [
            f"Purpose: {purpose}",
            f"Intent: {intent or 'unknown'}",
            f"Desired tone: {tone}",
            f"Recipient: {recipient or 'unknown'}",
            f"Greeting name (if known): {greet_name or 'unknown'}",
            f"Include subject: {include_subject}",
            f"Length: {length}",
            f"Bullet points: {wants_bullets}",
            (f"Constraints:\n- " + "\n- ".join(constraints)) if constraints else "Constraints: (none)",
            "If a greeting name is provided, start with an appropriate greeting (e.g., 'Hi Jane,').",
            "Do not include placeholder names; use the provided sender name if present.",
        ]
        if sender_name:
            user_parts.append(f"Sender name: {sender_name}")
        if signoff:
            user_parts.append(f"Signoff: {signoff}")

        user = {"role": "user", "content": "\n".join(user_parts)}

        raw = openai_chat(self.model, system, user, json_mode=True)
        data = _coerce_json(raw)

        ok = bool(data.get("ok", True))
        subject = _strip_subject_prefix((data.get("subject") or "").strip())
        body = (data.get("body") or "").strip()

        body = _apply_placeholders(body, sender_name=sender_name, signoff=signoff)

        if include_subject and not subject:
            subject = purpose.split("\n", 1)[0].strip()
            subject = re.sub(r"^\s*(write|draft|create)\s*(an?\s*)?email\s*(about|to)?\s*[:\-]*\s*", "", subject, flags=re.I)
            subject = subject or "Quick sync"

        if not include_subject:
            subject = ""

        outline = data.get("outline") or []

        resp: Dict[str, Any] = {
            "ok": ok and bool(body.strip()),
            "subject": subject,
            "body": body,
            "outline": outline,
            "errors": [] if ok else (data.get("errors") or ["draft not ok"]),
        }
        if not resp["ok"]:
            resp["raw"] = data
        return resp
