# Security

Shotwright writes a plan on the machine where it runs.

- With no `GROK_API_KEY`, reference images stay on that machine. The local planner does not open a network connection.
- With `GROK_API_KEY` set, a planning chat can send the idea and the image bytes to `{GROK_BASE_URL}/chat/completions` (default `https://api.x.ai/v1`). That happens only for the planning steps, and only when the provider is `auto` or `grok`. `shotwright plan --provider local` and `plan_film` with `provider: local` do not send the images.
- The key is an `Authorization` header. Setup does not write it into MCP config. Do not put it in a command or in tool arguments.
- Tool results include local file paths and filenames, not image bytes.
- `grok-image` and `grok-video` are not called.

Report a vulnerability to the maintainer privately. This tree has no public issue tracker yet. Do not include a live API key in the report.
