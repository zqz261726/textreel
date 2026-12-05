#!/usr/bin/env node
"use strict";

const { spawnSync } = require("child_process");

const args = process.argv.slice(2);
const python = process.env.TEXTREEL_PYTHON || "python3";

function run(command, commandArgs) {
  const result = spawnSync(command, commandArgs, { stdio: "inherit" });
  if (result.error && result.error.code === "ENOENT") {
    return null;
  }
  return result.status === null ? 1 : result.status;
}

function pythonCanImport() {
  const result = spawnSync(python, ["-c", "import textreel"], { stdio: "ignore" });
  return result.status === 0;
}

if (pythonCanImport()) {
  process.exit(run(python, ["-m", "textreel", ...args]));
}

const fromUv = run("uvx", ["--from", "textreel", "textreel", ...args]);
if (fromUv === 0) {
  process.exit(0);
}

process.stderr.write(
  [
    "TextReel is not installed in this Python, and the published package could not be started.",
    "From a git checkout: python -m pip install -e \".[ui]\" && python -m textreel " + args.join(" "),
    "After the Python package textreel is on PyPI and the npm package textreel is published: npx -y textreel " + args.join(" "),
    "",
  ].join("\n"),
);
process.exit(fromUv === null ? 1 : fromUv);
