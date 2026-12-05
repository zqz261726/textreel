# TextReel

TextReel is an independent open-source planner for short films. An iOS App Store app also uses the name TextReel (TextReel-Text Video Maker). This project has its own interface and keeps its own branding and assets.

Any agent that can start a local MCP server and read a skill file can install and use TextReel, including Cursor, Claude Code, Codex, Grok Build, and Grok Bot.

TextReel turns an idea and optional reference images into a short-film plan: a script, a storyboard, image prompts, video prompts, and a generation plan that says which shot uses which file.

By default it does not render. `rendered` stays false until a requested image or video file is actually saved. Image and video generation use the official xAI APIs and run only when you ask for them and `XAI_API_KEY` or `GROK_API_KEY` is set. A saved video is one clip for the hero shot, not a cut of the full storyboard.

The local planner is the default. If `XAI_API_KEY` or `GROK_API_KEY` is set, the optional Grok planning chat can draft the same plan and attach the reference images. A failed planning chat falls back to the local planner. The key is not written into prompts, tool results, or config files.

## Quick start

These commands work from this checkout. They do not need a published package.

```bash
python -m pip install -e ".[ui]"
python -m textreel plan \
  --idea "做一个 20 秒的陶瓷杯短片" \
  --reference cup.png:product \
  --reference grade.png:style \
  --out ./textreel-out
```

That writes:

| File | Contents |
| --- | --- |
| `workflow.json` | The structured plan, including local reference paths |
| `script.md` | Title, outline, consistency notes |
| `storyboard.md` | Shot type, camera, lighting, motion, reference use |
| `prompts.md` | Image prompt, video prompt, and negative prompt per shot |
| `generation-plan.md` | Which file locks which shot. If generation ran, the result is stated above the plan |

```bash
python -m textreel plan \
  --idea "做一个 20 秒的陶瓷杯短片" \
  --reference cup.png:product \
  --generate images \
  --out ./textreel-out
python -m textreel generate --out ./textreel-out --generate video
python -m textreel --version
python -m textreel ui
python -m streamlit run app.py
```

`textreel ui` and `streamlit run app.py` open the same page. Upload one or more png, jpg, or webp frames, set a role (product, character, style, scene, other, or auto), and generate. Previews stay in `.session_refs/` for the session. Those files are gitignored. The prompts name the uploaded files and say how each shot may use them.

Leave the API keys empty to stay offline. `--generate none` is the default: the command above without `--generate` only writes the plan. Copy `.env.example` to `.env` when you want the planning chat or image and video generation.

`--generate images` writes one still per shot under `textreel-out/media/`. A shot with reference images uses `POST /v1/images/edits` and names each file as `<IMAGE_0>`, `<IMAGE_1>`, and so on. A product reference tells the model not to redesign the object. A shot with no reference uses `POST /v1/images/generations`.

`--generate video` writes one mp4 for the hero shot (the product lock, otherwise the clearest subject shot). The request is `POST /v1/videos/generations`, then `GET /v1/videos/{request_id}` until `status` is `done`. Reference images go in `reference_images`. A still from the image step, when one exists, is sent as `image` so the clip starts on that frame. Duration is the shot length clamped to 1–15 seconds. Resolution defaults to `480p`. If that call fails, the plan and any images already saved stay on disk, and `rendered` stays false.

The page has the same choice: plan only, images, video, or both. Plan only does not upload the references.

## Reference images

Roles:

- `product` locks shape, color, material, and marks. The hero shot says not to redesign the object.
- `character` locks the person who performs the action.
- `style` is applied to every shot as grade, contrast, and texture only.
- `scene` locks the place.
- `auto` treats the first image as a product unless the idea is about a person, the second as style, and the third as a scene.

Pass `--reference path` or `--reference path:role`. Repeat the flag. A Windows path such as `C:\photos\cup.png` is a path, not a role. Files must exist, be png/jpg/webp, and be at most 20 MB.

## Agent install

Any agent that can start a local stdio server and load a skill file can use TextReel. One command registers the common ones and writes the Grok Bot skill and connector card:

```bash
python -m textreel setup --dry-run
python -m textreel setup --yes
python -m textreel doctor
```

`--yes` writes the MCP server and the skill for Cursor, Claude Code, Codex, and Grok Build. It also writes the Grok Bot skill and the exact Command card. Repeat `--client` when you want a subset. Writing needs `--yes`. Preview with `--dry-run`. The command does not take an API key.

| Client | What `--yes` writes |
| --- | --- |
| Cursor | `~/.cursor/mcp.json` and `~/.cursor/skills/textreel/SKILL.md` |
| Claude Code | top-level `mcpServers.textreel` in `~/.claude.json`, plus `~/.claude/skills/textreel/SKILL.md` |
| Codex | `[mcp_servers.textreel]` in `~/.codex/config.toml`, plus `~/.agents/skills/textreel/SKILL.md` |
| Grok Build | `[mcp_servers.textreel]` in `~/.grok/config.toml`, plus `~/.agents/skills/textreel/SKILL.md` |
| Grok Bot | `~/.textreel/grok-bot/SKILL.md` and `~/.textreel/grok-bot/connector.json`, and the same skill at `~/.agents/skills/textreel/SKILL.md` |

The server command is the absolute interpreter and `-m textreel.mcp_server`. Setup backs up an existing file once, as `<name>.textreel-backup`, and leaves other servers in the same file alone. A `textreel` entry that does not point at this project is left in place unless you pass `--force`. Setup refuses to write through a symlink.

Cursor hosted agents do not read `~/.cursor/mcp.json`. For a project file, copy the `textreel` entry into `.cursor/mcp.json` yourself. This repo does not commit a machine-specific command.

Claude Code may keep user servers in a different key than the top-level `mcpServers` object. After setup, run `claude mcp get textreel`. If it is missing, register it with the same interpreter:

```bash
claude mcp add --transport stdio --scope user textreel -- python -m textreel.mcp_server
```

Codex and Grok Build can also use their own CLIs (`codex mcp add`, `grok mcp add`). The file setup above matches the stdio config those clients read.

The skill source is `textreel/skill/SKILL.md`. The same file is committed at `.agents/skills/textreel/SKILL.md`.

### Any other agent

Point the agent's MCP config at this stdio server and give it the skill file:

- Command: `python3`
- Arguments: `-m`, `textreel.mcp_server`
- Skill: `textreel/skill/SKILL.md`

The tools are `plan_film`, `generate_media`, and `list_providers`. With no `XAI_API_KEY` or `GROK_API_KEY`, they plan only. `rendered` stays false, and the server does not invent an image or a video.

### Grok Bot

Grok Bot is a first-class client. Its connector runs on the Bot's computer, which the bots on the account share, so the desktop app is where the connector is saved. Setup writes the skill and the card that go into that form. Docs: [Use the computer and apps](https://docs.x.ai/grok-bot/computer-and-apps), [MCP support](https://docs.x.ai/grok-bot/mcp), [Skills and routines](https://docs.x.ai/grok-bot/skills-routines-and-automations).

On the Bot's computer, keep the checkout at `/workspace/textreel`. Files there survive a computer update. A pip install does not, so run it again after Update, Recover, or Reset:

```bash
python3 -m pip install -e /workspace/textreel
```

In the Grok Bot desktop app: Connect apps → Add a custom connector → Add plugin.

| Field | Value until the packages are published |
| --- | --- |
| Name | `textreel` |
| Type | Command |
| Command | `python3` |
| Arguments | `-m textreel.mcp_server` |

The same computer can use Command `python3` and Arguments `/workspace/textreel/bin/textreel-mcp`. After the PyPI package `textreel` and the npm package `textreel` are published, the other command is Command `npx` and Arguments `-y textreel mcp`.

Ask the Bot to save `textreel/skill/SKILL.md` as a private skill named `textreel`. If a Bot cannot find it, open Connect apps, select the connected count next to the title, and enable the skill under Private skills. When `python -m textreel setup --yes` runs on the Bot's computer and `/workspace` is writable, it also writes `/workspace/textreel/SKILL.md`.

Do not put an API key in the command or the arguments. Set `XAI_API_KEY` or `GROK_API_KEY` in the environment on that computer when you want the planning chat or media generation. With no key, the tools plan only.

## MCP

The server speaks the legacy initialize handshake (protocol `2025-11-25`) and the per-request `_meta` revision (`2026-07-28`, including `server/discover`). stdout is JSON-RPC only.

Tools, in this order:

- `plan_film` — required `idea`. Optional `references`, `constraints`, `duration_seconds` (clamped to 6–120), `language` (`auto`, `zh`, `en`), `provider` (`auto`, `local`, `grok`), `generate` (`none`, `images`, `video`, `both`), `output_dir`. `generate` defaults to `none`.
- `generate_media` — `output_dir` plus `generate` of `images`, `video`, or `both`, for a plan that is already on disk.
- `list_providers` — `local` is connected and does not render. `grok` is the planning chat and does not render. `grok-image` and `grok-video` have `renders_media: true` because those calls exist. `connected` is true only when `XAI_API_KEY` or `GROK_API_KEY` is set. Listing providers does not render anything.

`provider: grok` without a key returns a tool error (`isError: true`) and does not invent a plan. A missing image path does the same. `generate` other than `none` without a key, or a failed media call, keeps the plan, sets `rendered` false, and returns `isError: true`. Tool results include filenames and local paths, not image bytes and not the API key.

```bash
python -m textreel mcp
```

## Environment

| Variable | Role |
| --- | --- |
| `XAI_API_KEY` | Official xAI key. Used for the planning chat and for image and video generation. |
| `GROK_API_KEY` | Accepted when `XAI_API_KEY` is unset. Same uses. |
| `GROK_BASE_URL` | Default `https://api.x.ai/v1`. Planning calls `{base}/chat/completions`. Images call `{base}/images/generations` or `{base}/images/edits`. Video calls `{base}/videos/generations` and `{base}/videos/{request_id}`. |
| `GROK_MODEL` | Planning model. Default `grok-4`. |
| `GROK_IMAGE_MODEL` | Default `grok-imagine-image-2.0`. |
| `GROK_VIDEO_MODEL` | Default `grok-imagine-video-1.5`. |
| `GROK_IMAGE_QUALITY` | `low` (default), `medium`, or `auto`. |
| `GROK_IMAGE_RESOLUTION` | `1k` (default) or `2k`. |
| `GROK_VIDEO_RESOLUTION` | `480p` (default), `720p`, or `1080p`. Reference-to-video is sent at `720p` when `1080p` is set, because that mode stops at 720p. |
| `TEXTREEL_PYTHON` | Interpreter used by `bin/textreel.js`. |

The key is sent only as an `Authorization` header. It is stripped from error text. Docs: [image generation](https://docs.x.ai/developers/model-capabilities/images/generation), [video generation](https://docs.x.ai/developers/model-capabilities/video/generation), [image-to-video](https://docs.x.ai/developers/model-capabilities/video/image-to-video), [reference-to-video](https://docs.x.ai/developers/model-capabilities/video/reference-to-video).

## Live check

Run this on a machine where `XAI_API_KEY` or `GROK_API_KEY` is already in the environment. The command reads that variable and does not accept the key as an argument. It does not print the key.

```bash
export XAI_API_KEY=...   # official name; GROK_API_KEY works if XAI_API_KEY is unset
python -m textreel live-test --out ./textreel-live
```

That makes two calls:

- one image, `POST /v1/images/generations`, model `grok-imagine-image-2.0`, `quality` `low`, `resolution` `1k`
- one video, `POST /v1/videos/generations` then `GET /v1/videos/{request_id}`, model `grok-imagine-video-1.5-lite`, `duration` 1, `resolution` `480p`

Files: `textreel-live/live-image.jpg` (or `.png`), `textreel-live/live-video.mp4`, and `textreel-live/manifest.json`. `rendered: true` means those files were saved. `--image-only` or `--video-only` skips the other call. Exit 2 means no key. Exit 1 means a call failed and nothing was invented in its place.

Docs: [quickstart](https://docs.x.ai/developers/quickstart), [image generation](https://docs.x.ai/developers/model-capabilities/images/generation), [video generation](https://docs.x.ai/developers/model-capabilities/video/generation).

## Tests

```bash
python -m unittest discover -s tests -v
node --check bin/textreel.js
TEXTREEL_PYTHON=python3 node bin/textreel.js --version
```

## Packages

Confirmed names. This tree does not publish them. Re-check PyPI, npm, and GitHub before a later release.

| Name | Where | Status |
| --- | --- | --- |
| TextReel | Display name | This planner |
| `textreel` | Python import and PyPI | Not published |
| `textreel` | npm package and binary | Not published |
| `textreel` | GitHub repository | Name confirmed. Owner not chosen. This tree does not create the repository. |

`npx -y textreel` does nothing useful until both the PyPI package and the npm package exist. Use the checkout commands above until then.

Publishing steps are in [RELEASING.md](RELEASING.md).

## Layout

```
textreel/          planner, CLI, MCP server, Streamlit UI, skill
app.py               streamlit run app.py
agent.py             compatibility imports
tests/               planner, prompt, MCP, CLI, and setup tests
bin/textreel.js    npm bin; uses a local install, then uvx after PyPI publication
bin/textreel-mcp    checkout launcher for a Grok Bot Command connector
.agents/skills/      the same SKILL.md agents can discover in this repo
```

## License

MIT. See [LICENSE](LICENSE).
