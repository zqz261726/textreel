"""Which generation backends exist, and which of them this install can call.

Image and video providers are reserved names. Nothing in this module calls them.
"""

from __future__ import annotations

import os

PROVIDERS = (
    {
        "id": "local",
        "kind": "planner",
        "renders_media": False,
        "description": "On-device planner. Writes the script, storyboard, prompts, and generation plan. No network call.",
    },
    {
        "id": "grok",
        "kind": "planner",
        "renders_media": False,
        "env": "GROK_API_KEY",
        "description": (
            "Optional planning chat at GROK_BASE_URL (default https://api.x.ai/v1/chat/completions). "
            "Reference images are attached to that chat. It does not render video."
        ),
    },
    {
        "id": "grok-image",
        "kind": "image",
        "renders_media": False,
        "description": "Reserved image-generation hook. Not called. No request is built for it.",
    },
    {
        "id": "grok-video",
        "kind": "video",
        "renders_media": False,
        "description": "Reserved video-generation hook. Not called. No request is built for it.",
    },
)


def provider_status() -> list[dict]:
    key = os.getenv("GROK_API_KEY", "").strip()
    rows = []
    for item in PROVIDERS:
        row = dict(item)
        if item["id"] == "local":
            row["connected"] = True
        elif item["id"] == "grok":
            row["connected"] = bool(key)
            row["model"] = os.getenv("GROK_MODEL", "grok-4")
        else:
            row["connected"] = False
        rows.append(row)
    return rows
