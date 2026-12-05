"""Stdio MCP server for TextReel.

Speaks the modern MCP revision (2026-07-28: per-request ``_meta``, ``server/discover``)
and the legacy initialize handshake (2025-11-25) so current coding agents can connect.
Stdout is JSON-RPC only. Logs go to stderr.

This server plans by default. It saves images or video only when generate is requested and the xAI call succeeds.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, TextIO

from textreel import __version__
from textreel.engine import _safe_error
from textreel.jobs import generate_saved_job, job_summary, parse_reference_arg, plan_job, references_from_specs
from textreel.providers import provider_status

PROTOCOL_MODERN = "2026-07-28"
PROTOCOL_LEGACY = "2025-11-25"
SUPPORTED_VERSIONS = [PROTOCOL_MODERN, PROTOCOL_LEGACY]
SERVER_INFO = {"name": "textreel", "version": __version__}
INSTRUCTIONS = (
    "TextReel turns an idea and optional reference images into a script, a storyboard, "
    "image prompts, video prompts, and a generation plan. "
    "Call plan_film. Leave generate unset, or set it to none, to plan only. "
    "rendered is true only when the requested image or video files were saved. "
    "A saved video is one clip for the hero shot, not a cut of the full storyboard. "
    "Do not tell the user that a video was generated unless video_rendered is true. "
    "Reference images are local file paths. "
    "grok-image calls POST /v1/images/generations or /v1/images/edits. "
    "grok-video calls POST /v1/videos/generations and polls GET /v1/videos/{request_id}. "
    "Both need XAI_API_KEY or GROK_API_KEY and are used only when generation is requested. "
    "Any agent can call these tools, including Grok Bot. With no API key, plan only and leave rendered false."
)

_ROLE_SCHEMA = {
    "type": "string",
    "enum": ["auto", "product", "character", "style", "scene", "other"],
}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "plan_film",
        "title": "Plan a short film",
        "description": (
            "Plan a short film from an idea and optional reference images. "
            "Returns a script, storyboard, per-shot image and video prompts, and a generation plan. "
            "Reference images change which shot locks which file. "
            "By default this does not render. Set generate to images, video, or both to call "
            "the xAI image and video APIs after the plan is written. "
            "rendered is true only when those files were saved. "
            "Use provider local unless the user explicitly wants the Grok planning chat."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "idea": {"type": "string", "description": "What the film is about, in Chinese or English."},
                "references": {
                    "type": "array",
                    "description": "Local image files. Each entry is a path, or an object with path and role.",
                    "items": {
                        "oneOf": [
                            {"type": "string"},
                            {
                                "type": "object",
                                "properties": {
                                    "path": {"type": "string"},
                                    "role": _ROLE_SCHEMA,
                                },
                                "required": ["path"],
                            },
                        ]
                    },
                },
                "constraints": {
                    "type": "string",
                    "description": "Extra limits, such as no on-screen text or no visible face.",
                },
                "duration_seconds": {
                    "type": "integer",
                    "minimum": 6,
                    "maximum": 120,
                    "description": "Target length. Values outside 6–120 are clamped.",
                },
                "language": {
                    "type": "string",
                    "enum": ["auto", "zh", "en"],
                    "description": "Language of the plan. auto follows the idea.",
                },
                "provider": {
                    "type": "string",
                    "enum": ["auto", "local", "grok"],
                    "description": "auto uses Grok only when XAI_API_KEY or GROK_API_KEY is set, and otherwise the local planner.",
                },
                "output_dir": {
                    "type": "string",
                    "description": "If set, write workflow.json, script.md, storyboard.md, prompts.md, and generation-plan.md here. Required when generate is not none.",
                },
                "generate": {
                    "type": "string",
                    "enum": ["none", "images", "video", "both"],
                    "description": "none keeps the plan only. images, video, or both call the xAI media APIs and save files under output_dir/media.",
                },
            },
            "required": ["idea"],
        },
        "annotations": {
            "readOnlyHint": False,
            "destructiveHint": False,
            "openWorldHint": False,
        },
    },
    {
        "name": "list_providers",
        "title": "List planning and generation providers",
        "description": (
            "List planner and media providers. "
            "connected means a key is set for that provider. "
            "renders_media means a requested generation can write image or video files. "
            "It does not mean a file has already been rendered."
        ),
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "generate_media",
        "title": "Generate images or video from a saved plan",
        "description": (
            "Read workflow.json from output_dir and call the xAI image and/or video API. "
            "Requires XAI_API_KEY or GROK_API_KEY. "
            "On failure the plan is kept and rendered stays false. "
            "A video file is one hero-shot clip, not a finished cut of every shot."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "output_dir": {"type": "string", "description": "Directory that contains workflow.json."},
                "generate": {
                    "type": "string",
                    "enum": ["images", "video", "both"],
                    "description": "Which media to request.",
                },
            },
            "required": ["output_dir", "generate"],
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": True},
    },
]


def serve(stdin: TextIO | None = None, stdout: TextIO | None = None) -> None:
    incoming = stdin if stdin is not None else sys.stdin
    outgoing = stdout if stdout is not None else sys.stdout
    for line in incoming:
        if not line.strip():
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            _write(outgoing, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
            continue
        if not isinstance(message, dict):
            _write(outgoing, {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}})
            continue
        try:
            response = handle(message)
        except Exception as exc:  # noqa: BLE001 — one bad request must not kill the server
            response = _error(message.get("id"), -32603, _safe_error(exc))
        if response is not None:
            _write(outgoing, response)


def handle(message: dict) -> dict | None:
    if message.get("jsonrpc") != "2.0" or "method" not in message:
        return _error(message.get("id"), -32600, "Invalid Request")
    method = message["method"]
    if "id" not in message:
        return None
    params = message.get("params") or {}
    if not isinstance(params, dict):
        return _error(message["id"], -32602, "params must be an object")
    if method == "initialize":
        return _result(message["id"], _legacy_initialize(), modern=False)
    if method == "ping":
        if _is_modern(params):
            return _error(message["id"], -32601, "Method not found: ping")
        return _result(message["id"], {}, modern=False)
    if method == "server/discover":
        problem = _require_modern(message["id"], params)
        if problem:
            return problem
        return _result(message["id"], _discover(), modern=True)
    if method in {"tools/list", "tools/call"}:
        modern = _is_modern(params)
        if modern:
            problem = _require_modern(message["id"], params)
            if problem:
                return problem
        if method == "tools/list":
            return _result(message["id"], _tools_list(), modern=modern)
        return _call_tool(message["id"], params, modern=modern)
    return _error(message["id"], -32601, f"Method not found: {method}")


def _legacy_initialize() -> dict:
    return {
        "protocolVersion": PROTOCOL_LEGACY,
        "capabilities": {"tools": {"listChanged": False}},
        "serverInfo": SERVER_INFO,
        "instructions": INSTRUCTIONS,
    }


def _discover() -> dict:
    return {
        "supportedVersions": list(SUPPORTED_VERSIONS),
        "capabilities": {"tools": {"listChanged": False}},
        "instructions": INSTRUCTIONS,
        "ttlMs": 3_600_000,
        "cacheScope": "public",
        "_meta": {"io.modelcontextprotocol/serverInfo": SERVER_INFO},
    }


def _tools_list() -> dict:
    return {
        "tools": TOOLS,
        "ttlMs": 3_600_000,
        "cacheScope": "public",
    }


def _call_tool(request_id: Any, params: dict, *, modern: bool) -> dict:
    name = params.get("name")
    arguments = params.get("arguments") or {}
    if not isinstance(arguments, dict):
        return _error(request_id, -32602, "arguments must be an object")
    if name == "list_providers":
        payload = {"providers": provider_status(), "rendered": False}
        return _tool_result(request_id, payload, modern=modern)
    if name == "plan_film":
        try:
            payload = _plan(arguments)
        except ValueError as exc:
            return _tool_result(request_id, {"message": str(exc), "rendered": False}, modern=modern, is_error=True)
        failed = payload.get("generation_status") in {"failed", "partial"}
        return _tool_result(request_id, payload, modern=modern, is_error=failed)
    if name == "generate_media":
        try:
            payload = _generate(arguments)
        except ValueError as exc:
            return _tool_result(request_id, {"message": str(exc), "rendered": False}, modern=modern, is_error=True)
        failed = payload.get("generation_status") in {"failed", "partial"}
        return _tool_result(request_id, payload, modern=modern, is_error=failed)
    return _error(request_id, -32602, f"Unknown tool: {name}")


def _plan(arguments: dict) -> dict:
    idea = arguments.get("idea")
    if not isinstance(idea, str) or not idea.strip():
        raise ValueError("idea is required")
    specs: list[tuple[str, str]] = []
    for item in arguments.get("references") or []:
        if isinstance(item, str):
            specs.append(parse_reference_arg(item))
        elif isinstance(item, dict) and isinstance(item.get("path"), str):
            specs.append((item["path"], str(item.get("role") or "auto")))
        else:
            raise ValueError("each reference must be a path string or an object with path")
    references = references_from_specs(specs)
    duration = arguments.get("duration_seconds")
    if duration is not None and not isinstance(duration, int):
        raise ValueError("duration_seconds must be an integer")
    output = arguments.get("output_dir")
    output_dir = Path(output).expanduser() if isinstance(output, str) and output.strip() else None
    workflow, written = plan_job(
        idea,
        references,
        constraints=str(arguments.get("constraints") or ""),
        duration_override=duration,
        language=arguments.get("language") or "auto",
        provider=str(arguments.get("provider") or "auto"),
        output_dir=output_dir,
        generate=str(arguments.get("generate") or "none"),
    )
    return job_summary(workflow, written)


def _generate(arguments: dict) -> dict:
    output = arguments.get("output_dir")
    if not isinstance(output, str) or not output.strip():
        raise ValueError("output_dir is required")
    mode = arguments.get("generate")
    if mode not in {"images", "video", "both"}:
        raise ValueError("generate must be images, video, or both")
    output_dir = Path(output).expanduser()
    workflow = generate_saved_job(output_dir, mode)
    return job_summary(workflow, output_dir)


def _is_modern(params: dict) -> bool:
    meta = params.get("_meta")
    return isinstance(meta, dict) and "io.modelcontextprotocol/protocolVersion" in meta


def _require_modern(request_id: Any, params: dict) -> dict | None:
    meta = params.get("_meta")
    if not isinstance(meta, dict):
        return _error(request_id, -32602, "modern requests require params._meta")
    version = meta.get("io.modelcontextprotocol/protocolVersion")
    if version not in SUPPORTED_VERSIONS:
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {
                "code": -32022,
                "message": "Unsupported protocol version",
                "data": {"supported": list(SUPPORTED_VERSIONS), "requested": version},
            },
        }
    if "io.modelcontextprotocol/clientCapabilities" not in meta:
        return _error(request_id, -32602, "modern requests require clientCapabilities")
    if not isinstance(meta.get("io.modelcontextprotocol/clientCapabilities"), dict):
        return _error(request_id, -32602, "clientCapabilities must be an object")
    return None


def _result(request_id: Any, result: dict, *, modern: bool) -> dict:
    body = dict(result)
    if modern:
        body.setdefault("resultType", "complete")
        meta = dict(body.get("_meta") or {})
        meta.setdefault("io.modelcontextprotocol/serverInfo", SERVER_INFO)
        body["_meta"] = meta
    return {"jsonrpc": "2.0", "id": request_id, "result": body}


def _tool_result(request_id: Any, payload: dict, *, modern: bool, is_error: bool = False) -> dict:
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    result: dict[str, Any] = {
        "content": [{"type": "text", "text": text}],
        "structuredContent": payload,
        "isError": is_error,
    }
    return _result(request_id, result, modern=modern)


def _error(request_id: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _write(outgoing: TextIO, payload: dict) -> None:
    outgoing.write(json.dumps(payload, ensure_ascii=False) + "\n")
    outgoing.flush()


def main() -> int:
    print(f"textreel mcp {__version__} on stderr; stdout is JSON-RPC", file=sys.stderr)
    serve()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
