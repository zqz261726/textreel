---
name: textreel
description: >
  Plan a short film from an idea and optional reference images: script,
  storyboard, image prompts, video prompts, and a generation plan.
  Use when the user wants a shot list, a storyboard, cinematic prompts,
  a pre-production plan, or xAI image/video generation from that plan.
  rendered is true only when the requested files were saved. A saved
  video is one hero-shot clip, not a cut of the full storyboard.
when-to-use: >
  short film plan, storyboard, shot list, image prompt, video prompt,
  reference image, 分镜, 剧本, 参考图, 短视频规划
---

# TextReel

TextReel is an independent open-source short-film planner. It is separate from the iOS app TextReel-Text Video Maker and uses its own interface.

TextReel plans a short film. It writes a script, a shot list, prompts, and a generation plan. It renders images or video only when generation is requested and `XAI_API_KEY` or `GROK_API_KEY` is set. `rendered` is true only after those files are saved.

Use the MCP tools when the `textreel` server is connected. Otherwise use the CLI. Do not invent frames, file paths, or a video file.

Any agent that can start a local stdio MCP server and read a skill file can install and use TextReel. That includes Cursor, Claude Code, Codex, Grok Build, and Grok Bot.

Public repository: https://github.com/zqz261726/textreel. Product docs: README.md (English) and README.zh-CN.md (简体中文).

## Install

From a checkout, one command registers the common agents and writes the Grok Bot skill:

```bash
python -m textreel setup --yes
```

Preview with `python -m textreel setup --dry-run`. The command does not take an API key.

Generic stdio server, for any other agent:

- Command: `python3`
- Arguments: `-m`, `textreel.mcp_server`
- Skill file: `textreel/skill/SKILL.md`

Grok Bot runs the connector on the Bot's computer. In the desktop app: Connect apps → Add a custom connector → Type Command → Add plugin.

- Name: `textreel`
- Command: `python3`
- Arguments: `-m textreel.mcp_server`

Put the checkout at `/workspace/textreel` on that computer and run `python3 -m pip install -e /workspace/textreel` first. The same process can use Command `python3` and Arguments `/workspace/textreel/bin/textreel-mcp`. After the PyPI package `textreel` and the npm package `textreel` are published, Command `npx` and Arguments `-y textreel mcp` is the other command. Ask the Bot to save this file as a private skill named `textreel`. Do not put an API key in the command or the arguments. With no key, call `plan_film` and leave `generate` unset.

## Tools

### plan_film

Call this for the plan. Required argument: `idea` (Chinese or English).

Optional:

- `references`: local image paths. Each item is a string path or `{ "path", "role" }`. Roles: `product`, `character`, `style`, `scene`, `other`, `auto`.
- `constraints`: extra limits, such as no on-screen text.
- `duration_seconds`: 6–120. Other values are clamped.
- `language`: `auto`, `zh`, or `en`.
- `provider`: `auto` or `local`. Use `grok` only when the user explicitly wants the Grok planning chat and `list_providers` shows it connected.
- `generate`: `none` (default), `images`, `video`, or `both`. `none` does not call the image or video APIs.
- `output_dir`: directory for `workflow.json`, `script.md`, `storyboard.md`, `prompts.md`, and `generation-plan.md`. Required when `generate` is not `none`.

Read the tool result before answering. `rendered` is true only when every requested media kind was saved. `video_rendered` is true only when an mp4 was saved. That mp4 is one clip for the hero shot. Say so. Do not call the plan a finished film. `planner_note` says whether the local planner or the Grok planning chat ran. Quote the reference filenames the plan actually used.

### generate_media

Call this when a plan is already in `output_dir` and the user wants images or video. Arguments: `output_dir`, and `generate` of `images`, `video`, or `both`. If `isError` is true, keep the plan and do not invent files.

If the tool returns `isError`, fix the path or arguments and call it again. Do not invent a plan to hide the error.

### list_providers

Call this when the user asks what can generate media, or before selecting `provider: grok`.

- `local` plans on this machine and does not render.
- `grok` is a planning chat. `connected: true` means `XAI_API_KEY` or `GROK_API_KEY` is set. It does not render video.
- `grok-image` calls `POST /v1/images/generations`, or `POST /v1/images/edits` when the shot has reference images. Model `grok-imagine-image-2.0`. Product references are sent as `<IMAGE_n>` with an instruction not to redesign the object.
- `grok-video` calls `POST /v1/videos/generations` and polls `GET /v1/videos/{request_id}`. Model `grok-imagine-video-1.5`. It saves one hero-shot clip.
- `connected: false` means the key is missing. Do not claim those calls ran.

## CLI

From a checkout, after `python -m pip install -e ".[ui]"`. These commands work before any package is published:

```bash
python -m textreel plan --idea "做一个 20 秒的陶瓷杯短片" --reference cup.png:product --out ./textreel-out
python -m textreel plan --idea "做一个 20 秒的陶瓷杯短片" --reference cup.png:product --generate images --out ./textreel-out
python -m textreel generate --out ./textreel-out --generate video
python -m textreel ui
python -m textreel doctor
python -m textreel setup --dry-run
```

`--reference` may be repeated. `path:role` sets the role.

After the Python package `textreel` is on PyPI and the npm package `textreel` is published, `npx -y textreel plan ...` and `npx -y textreel mcp` are the install commands. Until both packages are published, those `npx` commands do not install this planner.

## Rules

- Reference images are files on the computer running TextReel. Pass paths. Do not paste image bytes into the chat.
- Do not put API keys in tool arguments, shell commands, or MCP config. Do not ask the user to paste a key. The live check is `python -m textreel live-test`, which reads `XAI_API_KEY` or `GROK_API_KEY` from the environment.
- If the user wants a finished video and `video_rendered` is false, say the plan was kept and no video file was saved.
- If `video_rendered` is true, give the mp4 path and say it is the hero shot, not a cut of every shot.
- The Streamlit page (`textreel ui` or `streamlit run app.py`) runs the same planner. Uploads there are session files, not a render.
