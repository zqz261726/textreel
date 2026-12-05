"""Read the xAI key and keep it out of errors.

The official environment variable is ``XAI_API_KEY``. ``GROK_API_KEY`` is the
name this project already used for the planning chat. Either one is accepted.
"""

from __future__ import annotations

import os

from dotenv import load_dotenv


def planning_api_key() -> str:
    load_dotenv(override=False)
    return (os.getenv("XAI_API_KEY") or os.getenv("GROK_API_KEY") or "").strip()


def redact(text: str) -> str:
    load_dotenv(override=False)
    redacted = text
    for name in ("XAI_API_KEY", "GROK_API_KEY"):
        secret = os.getenv(name, "").strip()
        if secret:
            redacted = redacted.replace(secret, "***")
    return redacted
