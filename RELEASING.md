# Releasing 0.1.0

Nothing in this file has been executed. Do not create a git tag, a public GitHub repository, a PyPI release, or an npm release until the maintainer confirms the GitHub account and the repository name.

Suggested names, checked on 2026-12-05 and not reserved by this project:

| Use | Name | Check that day |
| --- | --- | --- |
| Product, Python import, PyPI | `shotwright` | PyPI returned 404 |
| npm package | `shotwright-agents` | npm returned 404 |
| npm binary | `shotwright` | Provided by the `shotwright-agents` package |
| GitHub repository | `shotwright` | Owner not chosen. Do not invent one. |

The npm name `shotwright` returned 200. It is a different project (a Playwright walkthrough tool). Do not publish this planner under that name.

Re-check the registry responses before publishing. A 404 on that day is not a reservation.

## Order, after the name is confirmed

1. Create the public repository under the confirmed owner and name. Push this tree. Do not rewrite history to invent an author.
2. Confirm `python -m unittest discover -s tests -v` and `node --check bin/shotwright.js` on the release commit.
3. Tag `v0.1.0` on that commit. Use the notes in [CHANGELOG.md](CHANGELOG.md). Title the GitHub Release "Shotwright 0.1.0" and say that planning is the default, and that image or video files exist only after a requested xAI call succeeds.
4. Publish the Python package `shotwright` to PyPI from `pyproject.toml` (`python -m build` and `twine upload`). The version field is `0.1.0`.
5. Publish the npm package `shotwright-agents` from `package.json`. The published tarball only needs `bin/shotwright.js`, `README.md`, and `LICENSE`. The bin runs `python -m shotwright` when the Python package is installed, and otherwise `uvx --from shotwright`.
6. Smoke the published commands on a clean machine: `npx -y shotwright-agents --version` and `npx -y shotwright-agents mcp`. Update the README status table if the names differ from the suggestion.

Grok Bot's published connector is `npx -y shotwright-agents mcp`. Leave the checkout command in the README for people who have not published yet.

## Not in this release process

- No hosted MCP URL. Agents start the stdio server locally.
- Image and video generation are implemented against the official xAI REST APIs. Publishing this tree does not create an API key. A live call still needs `XAI_API_KEY` or `GROK_API_KEY` on the machine that runs Shotwright.
