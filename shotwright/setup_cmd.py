"""Register the local MCP server and install the Shotwright skill.

Grok Bot is documented, not written: its connector lives on the Bot's computer.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from shotwright import __version__

CLIENTS = ("cursor", "claude_code", "codex", "grok_build", "grok_bot")
WRITABLE = ("cursor", "claude_code", "codex", "grok_build")
SERVER_NAME = "shotwright"


def launch_command() -> list[str]:
    return [sys.executable, "-m", "shotwright.mcp_server"]


def skill_text() -> str:
    return (Path(__file__).resolve().parent / "skill" / "SKILL.md").read_text(encoding="utf-8")


def run_setup(
    clients: list[str],
    *,
    home: Path,
    dry_run: bool,
    skill: bool,
    force: bool,
) -> dict:
    unknown = [name for name in clients if name not in CLIENTS]
    if unknown:
        raise ValueError(f"unknown client: {', '.join(unknown)}")
    command = launch_command()
    plan = {
        "version": __version__,
        "dry_run": dry_run,
        "command": command,
        "clients": {},
        "skills": {},
        "manual": [],
    }
    for name in clients:
        if name == "grok_bot":
            plan["clients"][name] = {
                "state": "manual",
                "detail": grok_bot_instructions(),
            }
            plan["manual"].append(grok_bot_instructions())
            continue
        target = _client_target(home, name)
        current = _read_registration(target, name)
        if current["state"] == "foreign" and not force:
            plan["clients"][name] = current
            continue
        planned = {
            "state": "planned" if dry_run else "aligned",
            "path": str(target),
            "command": command,
        }
        if not dry_run:
            _write_registration(target, name, command)
        plan["clients"][name] = planned
        if skill:
            for destination in _skill_destinations(home, name):
                key = str(destination)
                if dry_run:
                    plan["skills"][key] = "planned"
                else:
                    _install_skill(destination)
                    plan["skills"][key] = "installed"
    if skill and any(name in WRITABLE for name in clients):
        shared = home / ".agents" / "skills" / SERVER_NAME
        key = str(shared)
        if dry_run:
            plan["skills"].setdefault(key, "planned")
        elif key not in plan["skills"]:
            _install_skill(shared)
            plan["skills"][key] = "installed"
    return plan


def run_doctor(home: Path) -> dict:
    command = launch_command()
    report: dict = {"version": __version__, "command": command, "clients": {}, "skills": {}}
    for name in CLIENTS:
        if name == "grok_bot":
            report["clients"][name] = {"state": "manual", "detail": grok_bot_instructions()}
            continue
        target = _client_target(home, name)
        observed = _read_registration(target, name)
        if observed["state"] == "aligned" and observed.get("command") != command:
            observed["state"] = "stale"
            observed["expected"] = command
        report["clients"][name] = observed
    for name in ("shared", *WRITABLE):
        destination = (home / ".agents" / "skills" / SERVER_NAME) if name == "shared" else _skill_destinations(home, name)[0]
        skill_file = destination / "SKILL.md"
        if _is_symlink(skill_file) or _is_symlink(destination):
            state = "unmanaged"
        elif not skill_file.is_file():
            state = "missing"
        else:
            state = "aligned" if skill_file.read_text(encoding="utf-8") == skill_text() else "stale"
        report["skills"][str(destination)] = {"state": state, "path": str(skill_file)}
    return report


def grok_bot_instructions() -> str:
    return (
        "Grok Bot runs a custom connector on the Bot's computer, not on this machine. "
        "Shotwright setup does not write a Grok Bot registration. "
        "In the Grok Bot desktop app, open Connect apps, choose Add a custom connector, "
        "name it shotwright, choose Command, and after the packages are published use "
        "command `npx` with arguments `-y`, `shotwright-agents`, `mcp`. "
        "From a checkout on that computer, install with `python -m pip install -e .` and use "
        "command `python3` with arguments `-m`, `shotwright.mcp_server`. "
        "Do not put API keys in the command or its arguments."
    )


def _client_target(home: Path, name: str) -> Path:
    if name == "cursor":
        return home / ".cursor" / "mcp.json"
    if name == "claude_code":
        return home / ".claude.json"
    if name == "codex":
        return home / ".codex" / "config.toml"
    if name == "grok_build":
        return home / ".grok" / "config.toml"
    raise ValueError(name)


def _skill_destinations(home: Path, name: str) -> list[Path]:
    if name == "cursor":
        return [home / ".cursor" / "skills" / SERVER_NAME]
    if name == "claude_code":
        return [home / ".claude" / "skills" / SERVER_NAME]
    if name in {"codex", "grok_build"}:
        return [home / ".agents" / "skills" / SERVER_NAME]
    return []


def _read_registration(path: Path, name: str) -> dict:
    if not path.exists():
        return {"state": "missing", "path": str(path)}
    if _is_symlink(path):
        return {"state": "unmanaged", "path": str(path), "detail": "refusing to follow a symlink"}
    try:
        if name in {"cursor", "claude_code"}:
            entry = _json_entry(_load_json(path), name)
        else:
            entry = _toml_entry(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return {"state": "unmanaged", "path": str(path), "detail": str(exc)}
    if entry is None:
        return {"state": "missing", "path": str(path)}
    if not _is_ours(entry):
        return {"state": "foreign", "path": str(path), "command": entry.get("command"), "args": entry.get("args")}
    command = [str(entry.get("command")), *[str(arg) for arg in entry.get("args") or []]]
    return {"state": "aligned", "path": str(path), "command": command}


def _write_registration(path: Path, name: str, command: list[str]) -> None:
    if _is_symlink(path):
        raise ValueError(f"refusing to write through a symlink: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        _backup_once(path)
    if name in {"cursor", "claude_code"}:
        data = _load_json(path) if path.exists() else {}
        servers = data.get("mcpServers")
        if servers is None:
            servers = {}
            data["mcpServers"] = servers
        if not isinstance(servers, dict):
            raise ValueError(f"{path} mcpServers is not an object")
        servers[SERVER_NAME] = {"type": "stdio", "command": command[0], "args": command[1:]}
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    body = "\n".join(
        [
            f"command = {_toml_string(command[0])}",
            "args = [" + ", ".join(_toml_string(arg) for arg in command[1:]) + "]",
            "startup_timeout_sec = 30" if name == "grok_build" else "startup_timeout_sec = 20",
            "tool_timeout_sec = 120",
        ]
    )
    path.write_text(_upsert_toml(existing, f"[mcp_servers.{SERVER_NAME}]", body), encoding="utf-8")


def _install_skill(destination: Path) -> None:
    if _is_symlink(destination) or _is_symlink(destination / "SKILL.md"):
        raise ValueError(f"refusing to write a skill through a symlink: {destination}")
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / "SKILL.md"
    if target.exists():
        _backup_once(target)
    target.write_text(skill_text(), encoding="utf-8")


def _json_entry(data: dict, name: str) -> dict | None:
    servers = data.get("mcpServers")
    if not isinstance(servers, dict):
        return None
    entry = servers.get(SERVER_NAME)
    return entry if isinstance(entry, dict) else None


def _toml_entry(text: str) -> dict | None:
    header = f"[mcp_servers.{SERVER_NAME}]"
    lines = text.splitlines()
    start = next((index for index, line in enumerate(lines) if line.strip() == header), None)
    if start is None:
        return None
    entry: dict = {"command": "", "args": []}
    for line in lines[start + 1 :]:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            break
        if stripped.startswith("command"):
            entry["command"] = _toml_unquote(stripped.split("=", 1)[1].strip())
        elif stripped.startswith("args"):
            raw = stripped.split("=", 1)[1].strip()
            entry["args"] = _toml_string_list(raw)
    return entry


def _is_ours(entry: dict) -> bool:
    command = str(entry.get("command") or "")
    args = [str(arg) for arg in entry.get("args") or []]
    blob = " ".join([Path(command).name, *args])
    return "shotwright.mcp_server" in blob or (Path(command).name == "shotwright" and "mcp" in args)


def _load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path} is not a JSON object")
    return data


def _backup_once(path: Path) -> None:
    backup = path.with_name(path.name + ".shotwright-backup")
    if backup.exists() or backup.is_symlink():
        return
    backup.write_bytes(path.read_bytes())


def _upsert_toml(text: str, header: str, body: str) -> str:
    lines = text.splitlines()
    block = [header, *body.splitlines()]
    start = next((index for index, line in enumerate(lines) if line.strip() == header), None)
    if start is None:
        if lines and lines[-1].strip():
            lines.append("")
        lines.extend(block)
        return "\n".join(lines).rstrip() + "\n"
    end = len(lines)
    for index in range(start + 1, len(lines)):
        stripped = lines[index].strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            end = index
            break
    merged = lines[:start] + block + ([""] if end < len(lines) and lines[end].strip() else []) + lines[end:]
    return "\n".join(merged).rstrip() + "\n"


def _toml_string(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _toml_unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return value[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return value


def _toml_string_list(value: str) -> list[str]:
    if not (value.startswith("[") and value.endswith("]")):
        return []
    inner = value[1:-1].strip()
    if not inner:
        return []
    parts = []
    current = []
    in_string = False
    escaped = False
    for char in inner:
        if in_string:
            current.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
            current = ['"']
            continue
        if char == "," and current:
            parts.append(_toml_unquote("".join(current).strip()))
            current = []
    if current:
        parts.append(_toml_unquote("".join(current).strip()))
    return [part for part in parts if part]


def _is_symlink(path: Path) -> bool:
    return path.is_symlink()
