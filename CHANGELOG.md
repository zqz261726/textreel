# Changelog

## 0.1.0

- Local planner writes a script, storyboard, image prompts, video prompts, and a generation plan from an idea.
- Reference images (product, character, style, scene) are named in the prompts and the plan. The Streamlit page stores uploads for the session and previews them.
- Optional Grok planning chat attaches those images when `GROK_API_KEY` is set. Failure falls back to the local planner. No image or video API is called.
- CLI: `shotwright plan`, `shotwright mcp`, `shotwright ui`, `shotwright setup`, `shotwright doctor`.
- Stdio MCP server for the legacy initialize handshake and the 2026-07-28 `_meta` revision. Tools: `plan_film`, `list_providers`.
- Setup registers Cursor, Claude Code, Codex, and Grok Build, and installs the `shotwright` skill. Grok Bot stays a manual command connector.
- npm wrapper package name is `shotwright-agents` because the npm name `shotwright` is already used by another project. The Python package name is `shotwright`. Neither package is published in this version.
