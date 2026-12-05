---
name: shotwright
description: >
  Plan a short film from an idea and optional reference images: script,
  storyboard, image prompts, video prompts, and a generation plan.
  Use when the user wants a shot list, a storyboard, cinematic prompts,
  or a pre-production plan for a short video. Do not use it to claim
  that images or video have been rendered.
when-to-use: >
  short film plan, storyboard, shot list, image prompt, video prompt,
  reference image, 分镜, 剧本, 参考图, 短视频规划
---

# Shotwright

Shotwright plans a short film. It writes a script, a shot list, prompts, and a generation plan. It does not render images or video.

Use the MCP tools when the `shotwright` server is connected. Otherwise use the CLI. Do not invent frames, file paths, or a video file.

## Tools

### plan_film

Call this for the plan. Required argument: `idea` (Chinese or English).

Optional:

- `references`: local image paths. Each item is a string path or `{ "path", "role" }`. Roles: `product`, `character`, `style`, `scene`, `other`, `auto`.
- `constraints`: extra limits, such as no on-screen text.
- `duration_seconds`: 6–120. Other values are clamped.
- `language`: `auto`, `zh`, or `en`.
- `provider`: `auto` or `local`. Use `grok` only when the user explicitly wants the Grok planning chat and `list_providers` shows it connected.
- `output_dir`: directory for `workflow.json`, `script.md`, `storyboard.md`, `prompts.md`, and `generation-plan.md`.

Read the tool result before answering. `rendered` is always false. `planner_note` says whether the local planner or the Grok planning chat ran. Quote the reference filenames the plan actually used, and which shot locks which file. Do not say a picture or a video was generated.

If the tool returns `isError`, fix the path or arguments and call it again. Do not invent a plan to hide the error.

### list_providers

Call this when the user asks what can generate media, or before selecting `provider: grok`.

- `local` plans on this machine.
- `grok` is a planning chat. `connected: true` means `GROK_API_KEY` is set. It still does not render video.
- `grok-image` and `grok-video` are reserved and not connected. Do not call them and do not describe their parameters.

## CLI

From a checkout, after `python -m pip install -e ".[ui]"`. These commands work before any package is published:

```bash
python -m shotwright plan --idea "做一个 20 秒的陶瓷杯短片" --reference cup.png:product --out ./shotwright-out
python -m shotwright ui
python -m shotwright doctor
```

`--reference` may be repeated. `path:role` sets the role.

After the Python package `shotwright` is on PyPI and the npm package `shotwright-agents` is published, `npx -y shotwright-agents plan ...` and `npx -y shotwright-agents mcp` are the install commands. The npm name `shotwright` belongs to a different project, so do not use it. Until both packages are published, those `npx` commands do not install this planner.

## Rules

- Reference images are files on the computer running Shotwright. Pass paths. Do not paste image bytes into the chat.
- Do not put API keys in tool arguments, shell commands, or MCP config.
- If the user wants a finished video, say Shotwright stopped at the plan and name the files it wrote.
- The Streamlit page (`shotwright ui` or `streamlit run app.py`) runs the same planner. Uploads there are session files, not a render.
