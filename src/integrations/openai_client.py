# src/integrations/openai_client.py
from __future__ import annotations
import os
from typing import Any, Dict, List, Optional, Tuple, Union

from openai import OpenAI

# cached client
_client: Optional[OpenAI] = None

def get_client() -> OpenAI:
    """Return a singleton OpenAI client (requires OPENAI_API_KEY)."""
    global _client
    if _client is None:
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is not set")
        _client = OpenAI(api_key=api_key)
    return _client


Message = Dict[str, str]

def _normalize_messages(objs: List[Union[str, tuple, list, dict]]) -> List[Message]:
    """Coerce various message forms into [{'role':..., 'content':...}, ...]."""
    out: List[Message] = []
    for obj in objs:
        if isinstance(obj, dict) and "role" in obj and "content" in obj:
            out.append({"role": str(obj["role"]), "content": str(obj["content"])})
        elif isinstance(obj, (list, tuple)) and len(obj) >= 2:
            role, content = obj[0], obj[1]
            out.append({"role": str(role), "content": str(content)})
        elif isinstance(obj, str):
            out.append({"role": "user", "content": obj})
        else:
            raise TypeError(f"Unsupported message type: {type(obj)}")
    return out


def openai_chat(
    *args: Any,
    model: Optional[str] = None,
    messages: Optional[List[Message]] = None,
    json_mode: bool = False,
    **kwargs: Any,
) -> Tuple[str, Dict[str, Any]]:
    """
    Flexible chat wrapper supporting both call styles:

      A) openai_chat(messages=[...], model="gpt-4o-mini", json_mode=True)
      B) openai_chat("gpt-4o-mini", system_msg, user_msg, json_mode=True)
         ^^^^^^^^^^^  model first, then one or more messages

    Returns: (text, meta)
    """
    client = get_client()

    # Resolve model + messages from flexible args
    resolved_model = model or os.getenv("OPENAI_MODEL", "gpt-4o-mini")

    if messages is not None:
        msgs = messages
    else:
        # interpret *args
        if args and isinstance(args[0], str):
            # style B: first positional is model
            resolved_model = args[0]
            rest = list(args[1:])
        else:
            # could be: openai_chat(system, user) or openai_chat([..])
            rest = list(args)

        if len(rest) == 1 and isinstance(rest[0], list):
            msgs = rest[0]  # already a list of messages
        else:
            msgs = rest  # variadic messages

    norm_messages = _normalize_messages(list(msgs))

    req_kwargs = dict(kwargs)
    if json_mode:
        # Request JSON in the new API
        req_kwargs["response_format"] = {"type": "json_object"}

    resp = client.chat.completions.create(
        model=resolved_model,
        messages=norm_messages,
        **req_kwargs,
    )

    choice = resp.choices[0]
    text = (choice.message.content or "").strip()
    meta: Dict[str, Any] = {
        "id": getattr(resp, "id", None),
        "model": getattr(resp, "model", resolved_model),
        "finish_reason": getattr(choice, "finish_reason", None),
    }
    usage = getattr(resp, "usage", None)
    if usage is not None:
        try:
            meta["usage"] = usage.dict()  # pydantic obj
        except Exception:
            meta["usage"] = {
                "prompt_tokens": getattr(usage, "prompt_tokens", None),
                "completion_tokens": getattr(usage, "completion_tokens", None),
                "total_tokens": getattr(usage, "total_tokens", None),
            }

    return text, meta
