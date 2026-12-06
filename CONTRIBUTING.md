# Contributing

TextReel plans a short film and can generate images or video only when that is requested. The local planner works with no API key. Reference images change the prompts and the generation plan. `rendered` is true only when the requested files were saved. A video file is one hero-shot clip, not a finished cut of the storyboard.

This project is independent of the iOS App Store product also named TextReel. Keep branding and assets separate.

## Setup

Python 3.11 or newer. From a checkout:

```bash
python3 -m pip install -e ".[ui]"
python3 -m unittest discover -s tests -v
```

Do not commit `.env`, `.session_refs/`, or a machine-specific `.cursor/mcp.json`. API keys stay out of arguments, fixtures, and MCP config examples.

Docs are bilingual: keep [README.md](README.md) and [README.zh-CN.md](README.zh-CN.md) aligned when you change product claims.

## Tests to keep green

- `tests/test_workflow.py` — planner, cinematic prompts, reference locks, reserved Grok planning request.
- `tests/test_product.py` — job files, MCP handshake (legacy initialize and modern `server/discover`), tool errors, CLI, setup dry-run, skill file.
- `tests/test_media.py` — mocked image/video calls; `rendered` false without a key or on failure.

A planning-chat test must not call the network. Patch `textreel.engine.urllib.request.urlopen`. Run unit tests with `XAI_API_KEY` and `GROK_API_KEY` unset when reporting results.

## Pull requests

Describe the behavior a user or an agent can observe. If you add a provider, set `renders_media` only when that provider writes an image or video file, and say in both READMEs whether the call is implemented.

Public repository: [https://github.com/zqz261726/textreel](https://github.com/zqz261726/textreel).
