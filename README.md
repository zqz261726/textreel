# Shotwright

Shotwright turns an idea and optional reference images into a short-film plan: a script, a storyboard, image prompts, video prompts, and a generation plan that says which shot uses which file.

By default it does not render. `rendered` stays false until a requested image or video file is actually saved. Image and video generation use the official xAI APIs and run only when you ask for them and `XAI_API_KEY` or `GROK_API_KEY` is set. A saved video is one clip for the hero shot, not a cut of the full storyboard.

The local planner is the default. If `GROK_API_KEY` is set, the optional Grok planning chat can draft the same plan and attach the reference images. A failed planning chat falls back to the local planner. The key is not written into prompts, tool results, or config files.

## Quick start

These commands work from this checkout. They do not need a published package.

```bash
python -m pip install -e ".[ui]"
python -m shotwright plan \
  --idea "做一个 20 秒的陶瓷杯短片" \
  --reference cup.png:product \
  --reference grade.png:style \
  --out ./shotwright-out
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
python -m shotwright plan \
  --idea "做一个 20 秒的陶瓷杯短片" \
  --reference cup.png:product \
  --generate images \
  --out ./shotwright-out
python -m shotwright generate --out ./shotwright-out --generate video
python -m shotwright --version
python -m shotwright ui
python -m streamlit run app.py
```

`shotwright ui` and `streamlit run app.py` open the same page. Upload one or more png, jpg, or webp frames, set a role (product, character, style, scene, other, or auto), and generate. Previews stay in `.session_refs/` for the session. Those files are gitignored. The prompts name the uploaded files and say how each shot may use them.

Leave the API keys empty to stay offline. `--generate none` is the default: the command above without `--generate` only writes the plan. Copy `.env.example` to `.env` when you want the planning chat or image and video generation.

`--generate images` writes one still per shot under `shotwright-out/media/`. A shot with reference images uses `POST /v1/images/edits` and names each file as `<IMAGE_0>`, `<IMAGE_1>`, and so on. A product reference tells the model not to redesign the object. A shot with no reference uses `POST /v1/images/generations`.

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

`shotwright setup` registers the stdio MCP server with the current Python and copies the skill. Preview first. Writing needs `--yes`.

```bash
python -m shotwright setup \
  --client cursor \
  --client claude_code \
  --client codex \
  --client grok_build \
  --dry-run

python -m shotwright setup --client cursor --yes
python -m shotwright doctor
```

`--client grok_bot` prints manual steps and writes nothing. See below.

| Client | What `--yes` writes |
| --- | --- |
| Cursor | `~/.cursor/mcp.json` and `~/.cursor/skills/shotwright/SKILL.md` |
| Claude Code | top-level `mcpServers.shotwright` in `~/.claude.json`, plus `~/.claude/skills/shotwright/SKILL.md` |
| Codex | `[mcp_servers.shotwright]` in `~/.codex/config.toml`, plus `~/.agents/skills/shotwright/SKILL.md` |
| Grok Build | `[mcp_servers.shotwright]` in `~/.grok/config.toml`, plus `~/.agents/skills/shotwright/SKILL.md` |

The server command is the absolute interpreter and `-m shotwright.mcp_server`. Setup backs up an existing file once, as `<name>.shotwright-backup`, and leaves other servers in the same file alone. A `shotwright` entry that does not point at this project is left in place unless you pass `--force`. Setup refuses to write through a symlink.

Cursor hosted agents do not read `~/.cursor/mcp.json`. For a project file, copy the `shotwright` entry into `.cursor/mcp.json` yourself. This repo does not commit a machine-specific command.

Claude Code may keep user servers in a different key than the top-level `mcpServers` object. After setup, run `claude mcp get shotwright`. If it is missing, register it with the same interpreter:

```bash
claude mcp add --transport stdio --scope user shotwright -- python -m shotwright.mcp_server
```

Codex and Grok Build can also use their own CLIs (`codex mcp add`, `grok mcp add`). The file setup above matches the stdio config those clients read.

The skill source is `shotwright/skill/SKILL.md`. The same file is committed at `.agents/skills/shotwright/SKILL.md`.

### Grok Bot

Grok Bot runs a custom connector on the Bot's computer, which is shared by the bots on the account. Shotwright does not write that registration from your laptop.

In the Grok Bot desktop app: Connect apps → Add a custom connector → Command.

Until the packages are published, install this checkout on that computer and use:

- Command: `python3`
- Arguments: `-m`, `shotwright.mcp_server`

After PyPI and npm publication (see [RELEASING.md](RELEASING.md)):

- Command: `npx`
- Arguments: `-y`, `shotwright-agents`, `mcp`

Do not put an API key in the command or the arguments. Set `GROK_API_KEY` in the environment on that computer if you want the planning chat. The Bot computer does not keep a virtualenv across a reset; `/workspace` is the durable workspace.

## MCP

The server speaks the legacy initialize handshake (protocol `2025-11-25`) and the per-request `_meta` revision (`2026-07-28`, including `server/discover`). stdout is JSON-RPC only.

Tools, in this order:

- `plan_film` — required `idea`. Optional `references`, `constraints`, `duration_seconds` (clamped to 6–120), `language` (`auto`, `zh`, `en`), `provider` (`auto`, `local`, `grok`), `generate` (`none`, `images`, `video`, `both`), `output_dir`. `generate` defaults to `none`.
- `generate_media` — `output_dir` plus `generate` of `images`, `video`, or `both`, for a plan that is already on disk.
- `list_providers` — `local` is connected and does not render. `grok` is the planning chat and does not render. `grok-image` and `grok-video` have `renders_media: true` because those calls exist. `connected` is true only when `XAI_API_KEY` or `GROK_API_KEY` is set. Listing providers does not render anything.

`provider: grok` without a key returns a tool error (`isError: true`) and does not invent a plan. A missing image path does the same. `generate` other than `none` without a key, or a failed media call, keeps the plan, sets `rendered` false, and returns `isError: true`. Tool results include filenames and local paths, not image bytes and not the API key.

```bash
python -m shotwright mcp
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
| `SHOTWRIGHT_PYTHON` | Interpreter used by `bin/shotwright.js`. |

The key is sent only as an `Authorization` header. It is stripped from error text. Docs: [image generation](https://docs.x.ai/developers/model-capabilities/images/generation), [video generation](https://docs.x.ai/developers/model-capabilities/video/generation), [image-to-video](https://docs.x.ai/developers/model-capabilities/video/image-to-video), [reference-to-video](https://docs.x.ai/developers/model-capabilities/video/reference-to-video).

## Live check

Run this on a machine where `XAI_API_KEY` or `GROK_API_KEY` is already in the environment. The command reads that variable and does not accept the key as an argument. It does not print the key.

```bash
export XAI_API_KEY=...   # official name; GROK_API_KEY works if XAI_API_KEY is unset
python -m shotwright live-test --out ./shotwright-live
```

That makes two calls:

- one image, `POST /v1/images/generations`, model `grok-imagine-image-2.0`, `quality` `low`, `resolution` `1k`
- one video, `POST /v1/videos/generations` then `GET /v1/videos/{request_id}`, model `grok-imagine-video-1.5-lite`, `duration` 1, `resolution` `480p`

Files: `shotwright-live/live-image.jpg` (or `.png`), `shotwright-live/live-video.mp4`, and `shotwright-live/manifest.json`. `rendered: true` means those files were saved. `--image-only` or `--video-only` skips the other call. Exit 2 means no key. Exit 1 means a call failed and nothing was invented in its place.

Docs: [quickstart](https://docs.x.ai/developers/quickstart), [image generation](https://docs.x.ai/developers/model-capabilities/images/generation), [video generation](https://docs.x.ai/developers/model-capabilities/video/generation).

## Tests

```bash
python -m unittest discover -s tests -v
node --check bin/shotwright.js
SHOTWRIGHT_PYTHON=python3 node bin/shotwright.js --version
```

## Packages

| Name | Where | Status at the time of this tree |
| --- | --- | --- |
| `shotwright` | PyPI and the Python import | Not published. The name returned 404 on PyPI on 2026-12-05. Re-check before publishing. |
| `shotwright-agents` | npm, binary `shotwright` | Not published. The name returned 404 on npm on 2026-12-05. |
| `shotwright` | npm | Taken by an unrelated project. Do not publish this tool under that npm name. |

`npx -y shotwright-agents` does nothing useful until both the PyPI package and the npm package exist. Use the checkout commands above until then.

This tree is not a public GitHub repository. Publishing steps are in [RELEASING.md](RELEASING.md). No owner or repository name is chosen here.

## Layout

```
shotwright/          planner, CLI, MCP server, Streamlit UI, skill
app.py               streamlit run app.py
agent.py             compatibility imports
tests/               planner, prompt, MCP, CLI, and setup tests
bin/shotwright.js    npm bin; uses a local install, then uvx after PyPI publication
.agents/skills/      the same SKILL.md agents can discover in this repo
```

## License

MIT. See [LICENSE](LICENSE).
