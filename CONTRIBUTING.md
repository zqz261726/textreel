# Contributing

TextReel plans a short film and can generate images or video only when that is requested. The local planner works with no API key. Reference images change the prompts and the generation plan. `rendered` is true only when the requested files were saved. A video file is one hero-shot clip, not a finished cut of the storyboard.

## Setup

Python 3.11 or newer. From a checkout:

```bash
python -m pip install -e ".[ui]"
python -m unittest discover -s tests -v
```

Do not commit `.env`, `.session_refs/`, or a machine-specific `.cursor/mcp.json`. API keys stay out of arguments, fixtures, and MCP config examples.

## Tests to keep green

- `tests/test_workflow.py` covers the planner, cinematic prompts, reference locks, and the reserved Grok planning request.
- `tests/test_product.py` covers job files, the MCP handshake (legacy initialize and modern `server/discover`), tool errors, the CLI, setup's dry run, and the skill file.

A planning-chat test must not call the network. Patch `textreel.engine.urllib.request.urlopen`.

## Pull requests

Describe the behavior a user or an agent can observe. If you add a provider, set `renders_media` only when that provider writes an image or video file, and say in the README whether the call is implemented.

The public GitHub repository is not created yet. The confirmed repository name is `textreel`. Do not add an owner or repository URL until the maintainer publishes it.
