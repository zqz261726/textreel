# Contributing

Shotwright plans a short film. Changes should keep that boundary clear: the local planner works with no API key, reference images change the prompts and the generation plan, and nothing in the repository claims that an image or a video was rendered.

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

A planning-chat test must not call the network. Patch `shotwright.engine.urllib.request.urlopen`.

## Pull requests

Describe the behavior a user or an agent can observe. If you add a provider, `list_providers` must keep `renders_media: false` until a real media call exists, and the README must say whether that call is implemented.

The public GitHub repository is not created yet. Do not add an owner or repository URL until the maintainer names it.
