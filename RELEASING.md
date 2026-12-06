# Releasing 0.1.0

Confirmed names:

| Use | Name |
| --- | --- |
| Display name | TextReel |
| Python import and PyPI | `textreel` |
| npm package and binary | `textreel` |
| GitHub repository | [zqz261726/textreel](https://github.com/zqz261726/textreel) |

An iOS App Store app already uses the display name TextReel (TextReel-Text Video Maker). This project is an independent planner and keeps its own branding, interface, and assets.

## Done

1. Public repository [zqz261726/textreel](https://github.com/zqz261726/textreel) exists on default branch `main`.
2. Authentic development history is on `main` (force-pushed from Origin export tip `a6113fb`, then polish commits on top).
3. Annotated tag `v0.1.0` should match `pyproject.toml` / `package.json` / `textreel.__version__` = `0.1.0` when the maintainer tags.

## Still required for registry publish

PyPI and npm are **not** published from this tree until credentials exist.

1. Confirm `python3 -m unittest discover -s tests -v` and `node --check bin/textreel.js` on the release commit (with generation keys unset).
2. Tag `v0.1.0` on that commit. Use notes from [CHANGELOG.md](CHANGELOG.md). Optional GitHub Release title: "TextReel 0.1.0" — planning is the default; image or video files exist only after a requested xAI call succeeds.
3. Publish the Python package with a PyPI token:
   ```bash
   python3 -m pip install build twine
   python3 -m build
   TWINE_USERNAME=__token__ TWINE_PASSWORD=<pypi-token> python3 -m twine upload dist/*
   ```
   Missing today: `TWINE_PASSWORD` / `PYPI_TOKEN` (or equivalent) in the environment.
4. Publish the npm package with an npm token:
   ```bash
   npm publish --access public
   ```
   Missing today: `NPM_TOKEN` / `NODE_AUTH_TOKEN` in the environment. The published tarball only needs `bin/textreel.js`, `README.md`, and `LICENSE` (see `package.json` `files`).
5. Smoke on a clean machine: `npx -y textreel --version` and `npx -y textreel mcp`. Update the README status table after publish.

Grok Bot connector until registries exist: Command `python3`, Arguments `-m textreel.mcp_server`, from a checkout at `/workspace/textreel` on the Bot's computer. After both packages exist: Command `npx`, Arguments `-y textreel mcp`.

## Not in this release process

- No hosted MCP URL. Agents start the stdio server locally.
- Publishing this tree does not create an API key. A live call still needs `XAI_API_KEY` or `GROK_API_KEY` on the machine that runs TextReel.
