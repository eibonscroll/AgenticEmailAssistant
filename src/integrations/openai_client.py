# integrations/openai_client.py
from __future__ import annotations
import os
from functools import lru_cache
from typing import Optional
from openai import OpenAI

DEFAULT_TIMEOUT = float(os.getenv("OPENAI_TIMEOUT", "60"))

@lru_cache(maxsize=1)
def get_client() -> OpenAI:
    """
    Centralized OpenAI client.
    Respects OPENAI_API_KEY and optional OPENAI_BASE_URL / OPENAI_ORG_ID / OPENAI_PROJECT.
    """
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set.")
    base_url = os.getenv("OPENAI_BASE_URL") or None
    org = os.getenv("OPENAI_ORG_ID") or None
    project = os.getenv("OPENAI_PROJECT") or None
    client = OpenAI(api_key=api_key, base_url=base_url, organization=org, project=project, timeout=DEFAULT_TIMEOUT)
    return client
