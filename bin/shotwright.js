#!/usr/bin/env node
"use strict";

const { spawnSync } = require("child_process");

const args = process.argv.slice(2);
const python = process.env.SHOTWRIGHT_PYTHON || "python3";

function run(command, commandArgs) {
  const result = spawnSync(command, commandArgs, { stdio: "inherit" });
  if (result.error && result.error.code === "ENOENT") {
    return null;
  }
  return result.status === null ? 1 : result.status;
}

function pythonCanImport() {
  const result = spawnSync(python, ["-c", "import shotwright"], { stdio: "ignore" });
  return result.status === 0;
}

if (pythonCanImport()) {
  process.exit(run(python, ["-m", "shotwright", ...args]));
}

const fromUv = run("uvx", ["--from", "shotwright", "shotwright", ...args]);
if (fromUv === 0) {
  process.exit(0);
}

process.stderr.write(
  [
    "Shotwright is not installed in this Python, and the published package could not be started.",
    "From a git checkout: python -m pip install -e \".[ui]\" && python -m shotwright " + args.join(" "),
    "After the Python package shotwright is on PyPI and the npm package shotwright-agents is published: npx -y shotwright-agents " + args.join(" "),
    "",
  ].join("\n"),
);
process.exit(fromUv === null ? 1 : fromUv);
