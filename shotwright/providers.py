"""Which generation backends exist, and which of them this install can call.

``renders_media`` means the provider writes image or video files when generation
is requested. ``connected`` means a key is present. Neither field means a file
has already been rendered.
"""

from __future__ import annotations

import os

from shotwright.keys import planning_api_key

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
        "env": "XAI_API_KEY or GROK_API_KEY",
        "description": (
            "Optional planning chat at GROK_BASE_URL (default https://api.x.ai/v1/chat/completions). "
            "Reference images are attached to that chat. This provider does not render video."
        ),
    },
    {
        "id": "grok-image",
        "kind": "image",
        "renders_media": True,
        "description": (
            "POST /v1/images/generations, or /v1/images/edits when a shot has reference images. "
            "Model grok-imagine-image-2.0. Called only when generation is requested."
        ),
    },
    {
        "id": "grok-video",
        "kind": "video",
        "renders_media": True,
        "description": (
            "POST /v1/videos/generations, then GET /v1/videos/{request_id}. "
            "Model grok-imagine-video-1.5. One clip for the hero shot, not a cut of the full storyboard."
        ),
    },
)


def provider_status() -> list[dict]:
    key = planning_api_key()
    rows = []
    for item in PROVIDERS:
        row = dict(item)
        if item["id"] == "local":
            row["connected"] = True
        elif item["id"] == "grok":
            row["connected"] = bool(key)
            row["model"] = os.getenv("GROK_MODEL", "grok-4")
        elif item["id"] == "grok-image":
            row["connected"] = bool(key)
            row["model"] = os.getenv("GROK_IMAGE_MODEL", "grok-imagine-image-2.0")
        elif item["id"] == "grok-video":
            row["connected"] = bool(key)
            row["model"] = os.getenv("GROK_VIDEO_MODEL", "grok-imagine-video-1.5")
        else:
            row["connected"] = False
        rows.append(row)
    return rows
