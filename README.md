# TextReel

[English](README.md) | [简体中文](README.zh-CN.md)

**TextReel** is an open-source short-film planner for people and agents. Give it an idea and optional reference images; it writes a script, storyboard, image prompts, video prompts, and a generation plan. It does **not** render by default. Image or video files are saved only when you request generation and an official xAI call succeeds. `rendered` stays `false` when nothing was actually generated.

> **Not the iOS app.** An App Store product also uses the name TextReel (TextReel-Text Video Maker). This repository is an independent planner with its own interface, branding, and assets. It does not impersonate or copy that app.

Any agent that can start a local stdio MCP server and read a skill file can install and use TextReel — including Cursor, Claude Code, Codex, Grok Build, and **Grok Bot** (first-class).

**Repository:** [github.com/zqz261726/textreel](https://github.com/zqz261726/textreel) · **Version:** 0.1.0 · **License:** MIT

## Table of contents

- [What TextReel is / is not](#what-textreel-is--is-not)
- [Features](#features)
- [Quick start](#quick-start)
- [Reference images](#reference-images)
- [Agent install](#agent-install)
- [MCP](#mcp)
- [Environment](#environment)
- [Live check](#live-check)
- [Tests](#tests)
- [Packages](#packages)
- [Repository layout](#repository-layout)
- [Contributing](#contributing)
- [License](#license)

## What TextReel is / is not

| Is | Is not |
| --- | --- |
| A local short-film **planner** (script, storyboard, prompts, plan) | A finished video editor or auto-cutter |
| Offline by default; works with no API key | A hosted SaaS that requires an account |
| Optional official xAI image / video generation when you ask | A wrapper that invents fake media files |
| Stdio MCP + skill for any agent, including Grok Bot | The unrelated iOS/App Store TextReel app |
| One hero-shot clip when video generation succeeds | A full storyboard cut into a single film |

## Features

- **Local planner** — script, storyboard, image prompts, video prompts, generation plan from an idea.
- **Reference roles** — `product`, `character`, `style`, `scene`, `other`, `auto`; named in prompts and the plan.
- **Optional Grok planning chat** — attaches references when `XAI_API_KEY` or `GROK_API_KEY` is set; failure falls back to the local planner.
- **Optional media generation** — images via `POST /v1/images/generations` or `/v1/images/edits` (`grok-imagine-image-2.0`); video via `POST /v1/videos/generations` + poll (`grok-imagine-video-1.5`). One hero-shot clip, not a full cut. `rendered` stays false without a key or on failure.
- **CLI** — `plan`, `generate`, `live-test`, `mcp`, `ui`, `setup`, `doctor`.
- **Stdio MCP** — tools `plan_film`, `generate_media`, `list_providers` (legacy initialize + 2026-07-28 `_meta`).
- **Agent setup** — `textreel setup --yes` registers Cursor, Claude Code, Codex, Grok Build, and writes the Grok Bot skill + Command connector card. No API key in the command.
- **Streamlit UI** — upload references, plan, optionally generate.

## Quick start

These commands work from this checkout. They do not need a published PyPI or npm package.

```bash
python3 -m pip install -e ".[ui]"
python3 -m textreel plan \
  --idea "做一个 20 秒的陶瓷杯短片" \
  --reference cup.png:product \
  --reference grade.png:style \
  --out ./textreel-out
```

That writes:

| File | Contents |
| --- | --- |
| `workflow.json` | Structured plan, including local reference paths |
| `script.md` | Title, outline, consistency notes |
| `storyboard.md` | Shot type, camera, lighting, motion, reference use |
| `prompts.md` | Image, video, and negative prompts per shot |
| `generation-plan.md` | Which file locks which shot; generation result stated above the plan when it ran |

```bash
python3 -m textreel plan \
  --idea "做一个 20 秒的陶瓷杯短片" \
  --reference cup.png:product \
  --generate images \
  --out ./textreel-out
python3 -m textreel generate --out ./textreel-out --generate video
python3 -m textreel --version
python3 -m textreel ui
python3 -m streamlit run app.py
```

`textreel ui` and `streamlit run app.py` open the same page. Leave API keys empty to stay offline. `--generate none` is the default. Copy `.env.example` to `.env` only when you want the planning chat or media generation.

`--generate images` writes stills under `textreel-out/media/`. Shots with references use `/v1/images/edits` (`<IMAGE_0>`, …). Shots without references use `/v1/images/generations`.

`--generate video` writes one mp4 for the hero shot. Duration is the shot length clamped to 1–15 seconds. Resolution defaults to `480p`. If the call fails, the plan and any saved images stay on disk and `rendered` stays false.

## Reference images

Roles:

- `product` — locks shape, color, material, marks; hero shot must not redesign the object.
- `character` — locks the person who performs the action.
- `style` — grade, contrast, texture for every shot.
- `scene` — locks the place.
- `auto` — first image as product (unless the idea is about a person), second as style, third as scene.

Pass `--reference path` or `--reference path:role` (repeatable). Files must exist, be png/jpg/webp, and be at most 20 MB.

## Agent install

```bash
python3 -m textreel setup --dry-run
python3 -m textreel setup --yes
python3 -m textreel doctor
```

`--yes` writes MCP + skill for Cursor, Claude Code, Codex, and Grok Build, plus the Grok Bot skill and Command card. Preview with `--dry-run`. The command does not take an API key.

| Client | What `--yes` writes |
| --- | --- |
| Cursor | `~/.cursor/mcp.json` and `~/.cursor/skills/textreel/SKILL.md` |
| Claude Code | top-level `mcpServers.textreel` in `~/.claude.json`, plus `~/.claude/skills/textreel/SKILL.md` |
| Codex | `[mcp_servers.textreel]` in `~/.codex/config.toml`, plus `~/.agents/skills/textreel/SKILL.md` |
| Grok Build | `[mcp_servers.textreel]` in `~/.grok/config.toml`, plus `~/.agents/skills/textreel/SKILL.md` |
| Grok Bot | `~/.textreel/grok-bot/SKILL.md` and `connector.json`, and the same skill at `~/.agents/skills/textreel/SKILL.md` |

The server command is the absolute interpreter and `-m textreel.mcp_server`. Setup backs up an existing file once as `<name>.textreel-backup`. A `textreel` entry that does not point at this project is left alone unless you pass `--force`. Symlinks are refused.

### Any other agent

- **Command:** `python3`
- **Arguments:** `-m`, `textreel.mcp_server`
- **Skill:** `textreel/skill/SKILL.md`

Tools: `plan_film`, `generate_media`, `list_providers`. With no `XAI_API_KEY` / `GROK_API_KEY`, they plan only. `rendered` stays false.

### Grok Bot

Grok Bot is a first-class client. The connector runs on the Bot's computer. Docs: [computer and apps](https://docs.x.ai/grok-bot/computer-and-apps), [MCP](https://docs.x.ai/grok-bot/mcp), [skills](https://docs.x.ai/grok-bot/skills-routines-and-automations).

Keep the checkout at `/workspace/textreel` (survives computer updates). Re-run pip after Update / Recover / Reset:

```bash
python3 -m pip install -e /workspace/textreel
```

In the desktop app: **Connect apps → Add a custom connector → Add plugin**.

| Field | Value until PyPI + npm are published |
| --- | --- |
| Name | `textreel` |
| Type | Command |
| Command | `python3` |
| Arguments | `-m textreel.mcp_server` |

Alternatives on the same computer: Arguments `/workspace/textreel/bin/textreel-mcp`. After both packages are published: Command `npx`, Arguments `-y textreel mcp`.

Ask the Bot to save `textreel/skill/SKILL.md` as a private skill named `textreel`. Do not put an API key in the command or arguments. With no key, tools plan only.

## MCP

```bash
python3 -m textreel mcp
```

Protocol: legacy initialize (`2025-11-25`) and per-request `_meta` (`2026-07-28`, including `server/discover`). stdout is JSON-RPC only.

- `plan_film` — required `idea`. Optional `references`, `constraints`, `duration_seconds` (6–120), `language`, `provider`, `generate` (`none` default), `output_dir`.
- `generate_media` — `output_dir` + `generate` of `images` / `video` / `both`.
- `list_providers` — `local` plans only. `grok` is planning chat. `grok-image` / `grok-video` have `renders_media: true`. `connected` is true only when a key is set. Listing does not render.

`provider: grok` without a key returns `isError: true`. Generation without a key or a failed call keeps the plan, sets `rendered` false, and returns `isError: true`. Results include paths, not image bytes or the key.

## Environment

| Variable | Role |
| --- | --- |
| `XAI_API_KEY` | Official xAI key for planning chat and media |
| `GROK_API_KEY` | Used when `XAI_API_KEY` is unset |
| `GROK_BASE_URL` | Default `https://api.x.ai/v1` |
| `GROK_MODEL` | Planning model (default `grok-4`) |
| `GROK_IMAGE_MODEL` | Default `grok-imagine-image-2.0` |
| `GROK_VIDEO_MODEL` | Default `grok-imagine-video-1.5` |
| `GROK_IMAGE_QUALITY` | `low` (default), `medium`, or `auto` |
| `GROK_IMAGE_RESOLUTION` | `1k` (default) or `2k` |
| `GROK_VIDEO_RESOLUTION` | `480p` (default), `720p`, or `1080p` |
| `TEXTREEL_PYTHON` | Interpreter for `bin/textreel.js` |

The key is sent only as `Authorization`. It is stripped from error text.

## Live check

Only on a machine that already has `XAI_API_KEY` or `GROK_API_KEY`. The command does not accept the key as an argument and does not print it.

```bash
python3 -m textreel live-test --out ./textreel-live
```

One low-quality image and one 1-second `grok-imagine-video-1.5-lite` clip. Exit 2 = no key. Exit 1 = call failed (nothing invented).

## Tests

```bash
python3 -m unittest discover -s tests -v
node --check bin/textreel.js
TEXTREEL_PYTHON=python3 node bin/textreel.js --version
```

## Packages

| Name | Where | Status |
| --- | --- | --- |
| TextReel | Display name | This planner |
| `textreel` | Python import / PyPI | **Not published yet** (name free on PyPI as of 2026-12-06) |
| `textreel` | npm package / binary | **Not published yet** (name free on npm as of 2026-12-06) |
| `textreel` | GitHub | **Public:** [zqz261726/textreel](https://github.com/zqz261726/textreel) |

Until PyPI and npm exist, use the checkout commands above. `npx -y textreel` will not install this planner. Publishing steps: [RELEASING.md](RELEASING.md).

## Repository layout

```
textreel/                 Python package: planner, CLI, MCP, UI, skill
  cli.py                  textreel CLI entry (also python3 -m textreel)
  mcp_server.py           Stdio MCP server (python3 -m textreel.mcp_server)
  engine.py / jobs.py     Planning and job I/O
  xai_media.py            Official xAI image/video client
  setup_cmd.py            Agent registration (setup / doctor)
  skill/SKILL.md          Packaged skill source
  ui.py                   Streamlit UI
app.py                    streamlit run app.py
agent.py / models.py / prompts.py
                          Compatibility imports for the original layout
bin/textreel.js           npm bin wrapper
bin/textreel-mcp          Checkout launcher for Grok Bot Command connector
tests/                    Unit tests (planner, MCP, CLI, media mocks)
.agents/skills/textreel/  Same SKILL.md for agent discovery in-repo
.github/                  CI workflow and issue/PR templates
pyproject.toml            Python package metadata (version 0.1.0)
package.json              npm wrapper metadata (version 0.1.0)
CHANGELOG.md              Release notes
CONTRIBUTING.md           How to contribute
RELEASING.md              Publish checklist (PyPI / npm)
SECURITY.md               Security notes and reporting
LICENSE                   MIT
.env.example              Example env (no secrets)
README.md / README.zh-CN.md
                          English and Chinese product docs
```

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Please keep unit tests green and never commit `.env` or API keys.

## License

MIT. See [LICENSE](LICENSE).
