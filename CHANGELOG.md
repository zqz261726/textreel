# Changelog

## 0.1.0

- Local planner writes a script, storyboard, image prompts, video prompts, and a generation plan from an idea.
- Reference images (product, character, style, scene) are named in the prompts and the plan. The Streamlit page stores uploads for the session and previews them.
- Optional Grok planning chat attaches those images when `XAI_API_KEY` or `GROK_API_KEY` is set. Failure falls back to the local planner.
- Optional image and video generation, only when requested. Images use `POST /v1/images/generations` and `POST /v1/images/edits` (`grok-imagine-image-2.0`). Video uses `POST /v1/videos/generations` and `GET /v1/videos/{request_id}` (`grok-imagine-video-1.5`) and saves one hero-shot clip. `rendered` stays false when the key is missing or the call fails.
- `textreel live-test` runs one low-quality image and one 1-second `grok-imagine-video-1.5-lite` clip. It reads `XAI_API_KEY` or `GROK_API_KEY` from the environment and does not print the key.
- CLI: `textreel plan`, `generate`, `live-test`, `mcp`, `ui`, `setup`, `doctor`.
- Stdio MCP server for the legacy initialize handshake and the 2026-07-28 `_meta` revision. Tools: `plan_film`, `generate_media`, `list_providers`.
- `textreel setup --yes` registers Cursor, Claude Code, Codex, and Grok Build, and writes the Grok Bot skill plus the exact Command connector. Any agent that can start the stdio server and read the skill can plan. Grok Bot is called out with the desktop form fields. No API key goes in the command.
- Public repository: [zqz261726/textreel](https://github.com/zqz261726/textreel). Display name TextReel; Python/npm package name `textreel`. PyPI and npm are not published in this version. Independent of the iOS App Store product also named TextReel. Bilingual product docs: `README.md` (English) and `README.zh-CN.md` (简体中文).
