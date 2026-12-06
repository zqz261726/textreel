# Security

TextReel writes a plan on the machine where it runs.

- With neither `XAI_API_KEY` nor `GROK_API_KEY`, reference images stay on that machine. The local planner does not open a network connection. `textreel live-test` also refuses to call the network and does not accept a key as an argument.
- With `XAI_API_KEY` or `GROK_API_KEY` set, a planning chat can send the idea and the image bytes to `{GROK_BASE_URL}/chat/completions` (default `https://api.x.ai/v1`). That happens only for the planning steps, and only when the provider is `auto` or `grok`. `textreel plan --provider local` and `plan_film` with `provider: local` do not send the images for planning.
- The same key, when generation is requested, is sent as `Authorization: Bearer` to `/v1/images/generations`, `/v1/images/edits`, or `/v1/videos/generations`. Reference images travel in that JSON body as data URLs. They are not sent when generation is `none`.
- The key is not written into the JSON body, MCP config, logs, or error text. Do not put it in a command or in tool arguments.
- Tool results include local file paths and filenames, not image bytes.

Report a vulnerability privately via GitHub Security Advisories on [zqz261726/textreel](https://github.com/zqz261726/textreel), or open a private report to the maintainer. Do not include a live API key in the report.
