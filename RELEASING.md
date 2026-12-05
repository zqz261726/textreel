# Releasing 0.1.0

Nothing in this file has been executed. Do not create a git tag, a public GitHub repository, a PyPI release, or an npm release from this tree.

Confirmed names:

| Use | Name |
| --- | --- |
| Display name | TextReel |
| Python import and PyPI | `textreel` |
| npm package and binary | `textreel` |
| GitHub repository | `textreel` |

The GitHub owner is not chosen. Do not invent one. An iOS App Store app already uses the display name TextReel (TextReel-Text Video Maker). This project is an independent planner and keeps its own branding, interface, and assets.

Re-check PyPI, npm, and GitHub before publishing. The registry check on 2026-12-06 is not a reservation.

## Order, when the maintainer publishes

1. Create the public repository under the confirmed owner and name. Push this tree. Do not rewrite history to invent an author.
2. Confirm `python -m unittest discover -s tests -v` and `node --check bin/textreel.js` on the release commit.
3. Tag `v0.1.0` on that commit. Use the notes in [CHANGELOG.md](CHANGELOG.md). Title the GitHub Release "TextReel 0.1.0" and say that planning is the default, and that image or video files exist only after a requested xAI call succeeds.
4. Publish the Python package `textreel` to PyPI from `pyproject.toml` (`python -m build` and `twine upload`). The version field is `0.1.0`.
5. Publish the npm package `textreel` from `package.json`. The published tarball only needs `bin/textreel.js`, `README.md`, and `LICENSE`. The bin runs `python -m textreel` when the Python package is installed, and otherwise `uvx --from textreel`.
6. Smoke the published commands on a clean machine: `npx -y textreel --version` and `npx -y textreel mcp`. Update the README status table if a registry name is unavailable.

Grok Bot's published connector is Command `npx` and Arguments `-y textreel mcp`. Until then the README Command is `python3` with Arguments `-m textreel.mcp_server`, from a checkout at `/workspace/textreel` on the Bot's computer.

## Not in this release process

- No hosted MCP URL. Agents start the stdio server locally.
- Image and video generation are implemented against the official xAI REST APIs. Publishing this tree does not create an API key. A live call still needs `XAI_API_KEY` or `GROK_API_KEY` on the machine that runs TextReel.
