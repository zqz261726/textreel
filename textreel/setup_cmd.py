"""Register the local MCP server and install the TextReel skill.

One setup covers Cursor, Claude Code, Codex, Grok Build, and Grok Bot.
Grok Bot's connector is saved in the desktop app and runs on the Bot's computer.
Setup writes the skill and the exact command card. It does not put a key in either.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from textreel import __version__

CLIENTS = ("cursor", "claude_code", "codex", "grok_build", "grok_bot")
WRITABLE = ("cursor", "claude_code", "codex", "grok_build")
SERVER_NAME = "textreel"
WORKSPACE_DIR = Path("/workspace")
WORKSPACE_CHECKOUT = WORKSPACE_DIR / "textreel"


def launch_command() -> list[str]:
    return [sys.executable, "-m", "textreel.mcp_server"]


def skill_text() -> str:
    return (Path(__file__).resolve().parent / "skill" / "SKILL.md").read_text(encoding="utf-8")


def grok_bot_dir(home: Path) -> Path:
    return home / ".textreel" / "grok-bot"


def grok_bot_connector() -> dict:
    """Exact Command connector. The key stays out of the command and the arguments."""
    return {
        "name": SERVER_NAME,
        "type": "command",
        "command": "python3",
        "arguments": ["-m", "textreel.mcp_server"],
        "install": "python3 -m pip install -e /workspace/textreel",
        "workspace_script": {
            "command": "python3",
            "arguments": ["/workspace/textreel/bin/textreel-mcp"],
        },
        "published": {
            "command": "npx",
            "arguments": ["-y", "textreel", "mcp"],
        },
    }


def grok_bot_instructions() -> str:
    connector = grok_bot_connector()
    args = " ".join(connector["arguments"])
    published = " ".join(connector["published"]["arguments"])
    script_args = " ".join(connector["workspace_script"]["arguments"])
    return (
        "Grok Bot runs this connector on the Bot's computer, which is shared by the bots on the account. "
        "In the desktop app, open Connect apps, choose Add a custom connector, set Type to Command, "
        f"set Name to {connector['name']}, set Command to {connector['command']}, "
        f"set Arguments to {args}, and choose Add plugin. "
        f"On that computer, put this checkout at /workspace/textreel and run `{connector['install']}` first. "
        f"The same server can be started with Command python3 and Arguments {script_args}. "
        "After the PyPI package textreel and the npm package textreel are published, "
        f"Command npx with Arguments {published} is the other command. "
        "The skill file is textreel/skill/SKILL.md. Ask the Bot to save that file as a private skill named textreel, "
        "and enable it under Connect apps, Private skills, if a Bot does not find it. "
        "Do not put an API key in the command, the arguments, or the skill. "
        "With no key the tools plan only and rendered stays false. "
        "A pip install on the Bot's computer is removed by Update, Recover, or Reset; the files in /workspace stay, so run the install again."
    )


def grok_bot_workspace() -> Path | None:
    path = WORKSPACE_DIR
    if path.is_symlink() or not path.is_dir():
        return None
    if not os.access(path, os.W_OK):
        return None
    return path


def run_setup(
    clients: list[str],
    *,
    home: Path,
    dry_run: bool,
    skill: bool,
    force: bool,
    workspace: Path | None = None,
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
            plan["clients"][name] = _setup_grok_bot(home, dry_run=dry_run, skill=skill, workspace=workspace)
            plan["manual"].append(plan["clients"][name]["detail"])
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
    if skill and (any(name in WRITABLE for name in clients) or "grok_bot" in clients):
        shared = home / ".agents" / "skills" / SERVER_NAME
        key = str(shared)
        if dry_run:
            plan["skills"].setdefault(key, "planned")
        elif key not in plan["skills"]:
            _install_skill(shared)
            plan["skills"][key] = "installed"
    return plan


def run_doctor(home: Path, workspace: Path | None = None) -> dict:
    command = launch_command()
    report: dict = {"version": __version__, "command": command, "clients": {}, "skills": {}}
    for name in CLIENTS:
        if name == "grok_bot":
            report["clients"][name] = _observe_grok_bot(home, workspace)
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
    bundle = grok_bot_dir(home) / "SKILL.md"
    report["skills"][str(bundle.parent)] = _skill_state(bundle)
    if workspace is not None:
        report["skills"][str(workspace / "textreel")] = _skill_state(workspace / "textreel" / "SKILL.md")
    return report


def _setup_grok_bot(home: Path, *, dry_run: bool, skill: bool, workspace: Path | None) -> dict:
    bundle = grok_bot_dir(home)
    row = {
        "state": "planned" if dry_run else "ready",
        "detail": grok_bot_instructions(),
        "connector": grok_bot_connector(),
        "skill": str(bundle / "SKILL.md"),
        "desktop": "Connect apps → Add a custom connector → Command → Add plugin",
    }
    if dry_run or not skill:
        if not dry_run:
            row["state"] = "ready" if (bundle / "SKILL.md").is_file() else "missing"
        return row
    _install_skill(bundle)
    _write_connector_card(bundle / "connector.json")
    if workspace is not None:
        destination = workspace / "textreel"
        _install_skill(destination)
        _write_connector_card(destination / "connector.json")
        row["workspace_skill"] = str(destination / "SKILL.md")
    return row


def _observe_grok_bot(home: Path, workspace: Path | None) -> dict:
    bundle = grok_bot_dir(home)
    skill_file = bundle / "SKILL.md"
    observed = _skill_state(skill_file)
    state = observed["state"]
    if state == "aligned":
        state = "ready"
    row = {
        "state": state,
        "detail": grok_bot_instructions(),
        "connector": grok_bot_connector(),
        "skill": str(skill_file),
        "desktop": "Connect apps → Add a custom connector → Command → Add plugin",
    }
    if workspace is not None:
        row["workspace_skill"] = str(workspace / "textreel" / "SKILL.md")
        row["workspace_state"] = _skill_state(workspace / "textreel" / "SKILL.md")["state"]
    return row


def _skill_state(skill_file: Path) -> dict:
    destination = skill_file.parent
    if _is_symlink(skill_file) or _is_symlink(destination):
        state = "unmanaged"
    elif not skill_file.is_file():
        state = "missing"
    else:
        state = "aligned" if skill_file.read_text(encoding="utf-8") == skill_text() else "stale"
    return {"state": state, "path": str(skill_file)}


def _write_connector_card(path: Path) -> None:
    if _is_symlink(path):
        raise ValueError(f"refusing to write through a symlink: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = grok_bot_connector()
    text = json.dumps(payload, indent=2) + "\n"
    path.write_text(text, encoding="utf-8")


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
    return "textreel.mcp_server" in blob or (Path(command).name == "textreel" and "mcp" in args)


def _load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path} is not a JSON object")
    return data


def _backup_once(path: Path) -> None:
    backup = path.with_name(path.name + ".textreel-backup")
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
