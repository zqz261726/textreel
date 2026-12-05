"""Stdio MCP server for Shotwright.

Speaks the modern MCP revision (2026-07-28: per-request ``_meta``, ``server/discover``)
and the legacy initialize handshake (2025-11-25) so current coding agents can connect.
Stdout is JSON-RPC only. Logs go to stderr.

This server plans. It does not render images or video.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, TextIO

from shotwright import __version__
from shotwright.engine import _safe_error
from shotwright.jobs import job_summary, parse_reference_arg, plan_job, references_from_specs
from shotwright.providers import provider_status

PROTOCOL_MODERN = "2026-07-28"
PROTOCOL_LEGACY = "2025-11-25"
SUPPORTED_VERSIONS = [PROTOCOL_MODERN, PROTOCOL_LEGACY]
SERVER_INFO = {"name": "shotwright", "version": __version__}
INSTRUCTIONS = (
    "Shotwright turns an idea and optional reference images into a script, a storyboard, "
    "image prompts, video prompts, and a generation plan. "
    "Call plan_film. The result is a plan: rendered is always false. "
    "Do not tell the user that pictures or video were generated. "
    "Reference images are local file paths. "
    "provider grok only runs the reserved planning chat when GROK_API_KEY is set; "
    "it still does not render video. grok-image and grok-video are not connected."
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
            "Does not render images or video. "
            "Use provider local (default) unless the user explicitly wants the Grok planning chat."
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
                    "description": "auto uses Grok only when GROK_API_KEY is set, and otherwise the local planner.",
                },
                "output_dir": {
                    "type": "string",
                    "description": "If set, write workflow.json, script.md, storyboard.md, prompts.md, and generation-plan.md here.",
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
            "List planner and reserved media providers. "
            "connected true only means that planner can be called. "
            "renders_media is false for every provider in this version."
        ),
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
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
        return _tool_result(request_id, payload, modern=modern)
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
    )
    return job_summary(workflow, written)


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
    print(f"shotwright mcp {__version__} on stderr; stdout is JSON-RPC", file=sys.stderr)
    serve()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
