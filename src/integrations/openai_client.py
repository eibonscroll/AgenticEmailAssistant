# src/integrations/openai_client.py
from __future__ import annotations
import os
from typing import Any, Dict, List, Tuple, Optional

from openai import OpenAI

# Singleton client
_client: Optional[OpenAI] = None

def get_client() -> OpenAI:
    """
    Returns a cached OpenAI client. Requires OPENAI_API_KEY in env.
    """
    global _client
    if _client is None:
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is not set")
        _client = OpenAI(api_key=api_key)
    return _client

def openai_chat(
    messages: List[Dict[str, str]],
    model: Optional[str] = None,
    **kwargs: Any,
) -> Tuple[str, Dict[str, Any]]:
    """
    Convenience wrapper used by agents that expect a simple function.
    Returns (text, meta) where text is the assistant content and meta has usage/details.
    """
    client = get_client()
    use_model = model or os.getenv("OPENAI_MODEL", "gpt-4o-mini")

    resp = client.chat.completions.create(
        model=use_model,
        messages=messages,
        **kwargs,
    )

    # Best-effort extraction
    choice = resp.choices[0]
    text = (choice.message.content or "").strip()

    meta: Dict[str, Any] = {
        "id": getattr(resp, "id", None),
        "model": getattr(resp, "model", use_model),
        "finish_reason": getattr(choice, "finish_reason", None),
    }
    # usage is a pydantic object in v2; guard it
    usage = getattr(resp, "usage", None)
    if usage is not None:
        try:
            meta["usage"] = usage.dict()  # type: ignore[attr-defined]
        except Exception:
            # fallback shape
            meta["usage"] = {
                "prompt_tokens": getattr(usage, "prompt_tokens", None),
                "completion_tokens": getattr(usage, "completion_tokens", None),
                "total_tokens": getattr(usage, "total_tokens", None),
            }

    return text, meta
