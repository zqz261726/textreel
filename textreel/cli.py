"""Command line: plan a job, serve MCP, open the UI, or register agents."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

from textreel import __version__
from textreel.jobs import generate_saved_job, parse_reference_arg, plan_job, references_from_specs
from textreel.keys import redact
from textreel.xai_media import run_live_probe
from textreel.mcp_server import main as serve_mcp
from textreel.setup_cmd import CLIENTS, grok_bot_workspace, run_doctor, run_setup


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="textreel",
        description="Plan a short film, and optionally generate images or a video clip with xAI.",
    )
    parser.add_argument("--version", action="version", version=f"textreel {__version__}")
    commands = parser.add_subparsers(dest="command")

    plan = commands.add_parser("plan", help="write a script, storyboard, prompts, and generation plan")
    plan.add_argument("--idea", help="the film idea")
    plan.add_argument("--idea-file", type=Path, help="read the idea from a UTF-8 text file")
    plan.add_argument(
        "--reference",
        action="append",
        default=[],
        help="image path, or path:role (product, character, style, scene, other, auto). Repeatable.",
    )
    plan.add_argument("--constraints", default="", help="extra limits that must show up in the plan")
    plan.add_argument("--duration", type=int, help="target seconds, clamped to 6–120")
    plan.add_argument("--language", choices=["auto", "zh", "en"], default="auto")
    plan.add_argument("--provider", choices=["auto", "local", "grok"], default="auto")
    plan.add_argument(
        "--generate",
        choices=["none", "images", "video", "both"],
        default="none",
        help="after planning, call the xAI image and/or video API. Default: none",
    )
    plan.add_argument("--out", type=Path, required=True, help="directory for workflow.json and the markdown files")
    plan.add_argument("--json", action="store_true", help="print the workflow JSON to stdout")

    generate = commands.add_parser("generate", help="generate images or video from an existing plan")
    generate.add_argument("--out", type=Path, required=True, help="directory that already contains workflow.json")
    generate.add_argument("--generate", choices=["images", "video", "both"], required=True)
    generate.add_argument("--json", action="store_true", help="print the workflow JSON to stdout")

    live = commands.add_parser(
        "live-test",
        help="one inexpensive live image and a 1-second video, using the key already in the environment",
    )
    live.add_argument(
        "--out",
        type=Path,
        default=Path("textreel-live"),
        help="directory for live-image, live-video.mp4, and manifest.json",
    )
    live.add_argument("--image-only", action="store_true", help="skip the video call")
    live.add_argument("--video-only", action="store_true", help="skip the image call")

    commands.add_parser("mcp", help="run the MCP server on stdin/stdout")

    ui = commands.add_parser("ui", help="open the local TextReel page")
    ui.add_argument("--port", type=int, default=8501)

    setup = commands.add_parser("setup", help="register the MCP server and install the skill")
    setup.add_argument(
        "--client",
        action="append",
        choices=CLIENTS,
        dest="clients",
        help="repeatable; omit to set up Cursor, Claude Code, Codex, Grok Build, and Grok Bot",
    )
    setup.add_argument("--dry-run", action="store_true", help="print the plan and write nothing")
    setup.add_argument("--yes", action="store_true", help="write without prompting")
    setup.add_argument("--no-skill", action="store_true")
    setup.add_argument("--force", action="store_true", help="replace a registration this project does not own")

    doctor = commands.add_parser("doctor", help="report MCP and skill registration")
    doctor.add_argument("--json", action="store_true", help=argparse.SUPPRESS)

    args = parser.parse_args(argv)
    if args.command == "plan":
        return _plan(args)
    if args.command == "generate":
        return _generate(args)
    if args.command == "live-test":
        return _live_test(args)
    if args.command == "mcp":
        return serve_mcp()
    if args.command == "ui":
        return _ui(args.port)
    if args.command == "setup":
        return _setup(args)
    if args.command == "doctor":
        print(json.dumps(run_doctor(Path.home(), workspace=grok_bot_workspace()), indent=2, ensure_ascii=False))
        return 0
    parser.print_help()
    return 2


def _plan(args: argparse.Namespace) -> int:
    idea = args.idea or ""
    if args.idea_file:
        idea = args.idea_file.read_text(encoding="utf-8")
    if not idea.strip():
        print("textreel plan needs --idea or --idea-file", file=sys.stderr)
        return 2
    try:
        references = references_from_specs([parse_reference_arg(item) for item in args.reference])
        workflow, output = plan_job(
            idea,
            references,
            constraints=args.constraints,
            duration_override=args.duration,
            language=args.language,
            provider=args.provider,
            output_dir=args.out,
            generate=args.generate,
        )
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return _print_workflow(workflow, output, as_json=args.json, generate=args.generate)


def _generate(args: argparse.Namespace) -> int:
    try:
        workflow = generate_saved_job(args.out, args.generate)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return _print_workflow(workflow, args.out, as_json=args.json, generate=args.generate)


def _print_workflow(workflow, output, *, as_json: bool, generate: str) -> int:
    media = workflow.media
    rendered = bool(media and media.rendered)
    if as_json:
        print(workflow.model_dump_json(indent=2))
    else:
        print(f"title: {workflow.title}")
        print(f"planner: {workflow.planner}")
        print(f"shots: {len(workflow.shots)}")
        print(f"duration: {workflow.total_duration:g}s")
        print(f"rendered: {str(rendered).lower()}")
        print(f"image_rendered: {str(bool(media and media.image_rendered)).lower()}")
        print(f"video_rendered: {str(bool(media and media.video_rendered)).lower()}")
        print(f"generation: {media.status if media else 'not_requested'}")
        print(f"wrote: {output}")
        print(workflow.planner_note)
        if media and media.note and media.status != "not_requested":
            print(media.note)
        for item in media.files if media else []:
            print(f"file: {item.kind} {item.path}")
    if media and media.error and not rendered:
        print(media.error, file=sys.stderr)
    if generate != "none" and not rendered:
        return 1
    return 0


def _live_test(args: argparse.Namespace) -> int:
    if args.image_only and args.video_only:
        print("Choose --image-only or --video-only, not both.", file=sys.stderr)
        return 2
    report = run_live_probe(
        args.out,
        image=not args.video_only,
        video=not args.image_only,
    )
    print(f"key_source: {report['key_source'] or 'unset'}")
    print(f"rendered: {str(report['rendered']).lower()}")
    print(f"image_rendered: {str(report['image_rendered']).lower()}")
    print(f"video_rendered: {str(report['video_rendered']).lower()}")
    if report["image_path"]:
        print(f"image: {report['image_path']}")
    if report["video_path"]:
        print(f"video: {report['video_path']}")
    print(f"wrote: {args.out / 'manifest.json'}")
    if report["error"]:
        print(redact(report["error"]), file=sys.stderr)
    if not report["key_source"]:
        return 2
    if not report["rendered"]:
        return 1
    return 0


def _ui(port: int) -> int:
    if shutil.which("streamlit") is None:
        try:
            import streamlit  # noqa: F401
        except ImportError:
            print('The UI needs Streamlit. Install it with: python -m pip install -e ".[ui]"', file=sys.stderr)
            return 1
    ui = Path(__file__).with_name("ui.py")
    command = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(ui),
        "--server.port",
        str(port),
        "--server.headless",
        "true",
    ]
    return subprocess.call(command)


def _setup(args: argparse.Namespace) -> int:
    clients = args.clients or list(CLIENTS)
    if not args.dry_run and not args.yes:
        print("Refusing to edit agent config without --yes. Re-run with --dry-run to preview.", file=sys.stderr)
        return 2
    try:
        report = run_setup(
            clients,
            home=Path.home(),
            dry_run=args.dry_run,
            skill=not args.no_skill,
            force=args.force,
            workspace=grok_bot_workspace(),
        )
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, ensure_ascii=False))
    grok_bot = report["clients"].get("grok_bot")
    if grok_bot and grok_bot.get("connector"):
        connector = grok_bot["connector"]
        print(
            "Grok Bot Command connector\n"
            f"  Name: {connector['name']}\n"
            f"  Command: {connector['command']}\n"
            f"  Arguments: {' '.join(connector['arguments'])}\n"
            f"  Skill: {grok_bot['skill']}",
            file=sys.stderr,
        )
    foreign = [name for name, row in report["clients"].items() if row.get("state") == "foreign"]
    if foreign:
        print(
            "Left existing registration alone for: " + ", ".join(foreign) + ". Use --force to replace it.",
            file=sys.stderr,
        )
        return 2
    return 0
