"""Run one planning job and write the files a person or an agent can read."""

from __future__ import annotations

from pathlib import Path

from shotwright.engine import VideoAgent, detect_language, guess_mime
from shotwright.models import ReferenceImage, Workflow
from shotwright.xai_media import GENERATE_MODES, render_workflow

ROLES = {"auto", "product", "character", "style", "scene", "other"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
MAX_IMAGE_BYTES = 20 * 1024 * 1024


def references_from_specs(specs: list[tuple[str, str]]) -> list[ReferenceImage]:
    """Build reference records from ``(path, role)`` pairs. Does not copy the files."""
    references: list[ReferenceImage] = []
    for index, (raw_path, role) in enumerate(specs, start=1):
        if role not in ROLES:
            raise ValueError(f"unknown reference role {role!r}; use one of {', '.join(sorted(ROLES))}")
        path = Path(raw_path).expanduser().resolve()
        if not path.is_file():
            raise ValueError(f"reference image not found: {raw_path}")
        if path.suffix.lower() not in IMAGE_SUFFIXES:
            raise ValueError(f"unsupported reference type {path.name}; use png, jpg, or webp")
        if path.stat().st_size > MAX_IMAGE_BYTES:
            raise ValueError(f"reference image is larger than 20 MB: {path.name}")
        references.append(
            ReferenceImage(
                id=f"ref_{index}",
                filename=path.name,
                mime_type=guess_mime("", path.name),
                role=role,
                path=str(path),
            )
        )
    return references


def parse_reference_arg(value: str) -> tuple[str, str]:
    """``path`` or ``path:role``. A Windows drive prefix is not a role."""
    if len(value) >= 3 and value[1] == ":" and value[2] in "\\/":
        return value, "auto"
    if ":" in value:
        path, role = value.rsplit(":", 1)
        if role in ROLES and path:
            return path, role
    return value, "auto"


def plan_job(
    idea: str,
    references: list[ReferenceImage] | None = None,
    *,
    constraints: str = "",
    duration_override: int | None = None,
    language: str | None = None,
    provider: str = "auto",
    output_dir: Path | None = None,
    generate: str = "none",
) -> tuple[Workflow, Path | None]:
    text = idea.strip()
    if not text:
        raise ValueError("idea is empty")
    if language not in {None, "auto", "zh", "en"}:
        raise ValueError("language must be auto, zh, or en")
    # Lock the language from the idea itself. The constraints heading is English
    # and must not flip a short Chinese idea into an English plan.
    lang = detect_language(text) if language in {None, "auto"} else language
    if constraints.strip():
        text = text + "\n\nConstraints (must be respected):\n" + constraints.strip()
    chosen = provider or "auto"
    if chosen not in {"auto", "local", "grok"}:
        raise ValueError("provider must be auto, local, or grok")
    if generate not in GENERATE_MODES:
        raise ValueError("generate must be none, images, video, or both")
    if chosen == "grok" and not VideoAgent().api_key:
        raise ValueError(
            "provider grok was requested, but XAI_API_KEY and GROK_API_KEY are not set. "
            "The local planner can still write the plan."
        )
    agent = VideoAgent(api_key="" if chosen == "local" else None)
    workflow = agent.create_workflow(
        text,
        references or [],
        duration_override=duration_override,
        language=lang,
    )
    written = write_job(workflow, output_dir) if output_dir is not None else None
    if generate != "none":
        workflow.media = _generate_into(workflow, generate, output_dir)
        if output_dir is not None:
            written = write_job(workflow, output_dir)
    return workflow, written


def generate_saved_job(output_dir: Path, generate: str) -> Workflow:
    """Generate media for a plan that is already in ``output_dir``."""
    path = output_dir / "workflow.json"
    if not path.is_file():
        raise ValueError(f"no workflow.json in {output_dir}")
    if generate not in {"images", "video", "both"}:
        raise ValueError("generate must be images, video, or both")
    workflow = Workflow.model_validate_json(path.read_text(encoding="utf-8"))
    workflow.media = render_workflow(workflow, generate=generate, output_dir=output_dir)
    write_job(workflow, output_dir)
    return workflow


def _generate_into(workflow: Workflow, generate: str, output_dir: Path | None):
    if output_dir is None:
        from shotwright.models import MediaReport

        message = "output_dir is required to save generated images or video. Nothing was rendered."
        return MediaReport(requested=generate, status="failed", note=message, error=message)
    return render_workflow(workflow, generate=generate, output_dir=output_dir)


def write_job(workflow: Workflow, directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    files = {
        "workflow.json": workflow.model_dump_json(indent=2) + "\n",
        "script.md": (workflow.raw_script or "") + "\n",
        "storyboard.md": (workflow.raw_storyboard or "") + "\n",
        "prompts.md": (workflow.raw_prompts or "") + "\n",
        "generation-plan.md": _plan_markdown(workflow),
    }
    for name, contents in files.items():
        (directory / name).write_text(contents, encoding="utf-8")
    return directory


def _plan_markdown(workflow: Workflow) -> str:
    base = (workflow.generation_plan or "").rstrip() + "\n"
    if workflow.media and workflow.media.note and workflow.media.status != "not_requested":
        return workflow.media.note.rstrip() + "\n\n---\n\n" + base
    return base


def job_summary(workflow: Workflow, output_dir: Path | None) -> dict:
    media = workflow.media
    summary = {
        "title": workflow.title,
        "planner": workflow.planner,
        "rendered": bool(media and media.rendered),
        "image_rendered": bool(media and media.image_rendered),
        "video_rendered": bool(media and media.video_rendered),
        "generation_status": media.status if media else "not_requested",
        "used_fallback": workflow.used_fallback,
        "total_duration": workflow.total_duration,
        "shot_count": len(workflow.shots),
        "reference_filenames": [ref.filename for ref in workflow.references],
        "output_dir": str(output_dir) if output_dir else "",
        "planner_note": workflow.planner_note,
        "media_files": [item.path for item in media.files] if media else [],
        "workflow": workflow.model_dump(),
    }
    if media and media.error:
        summary["message"] = media.error
    if media and media.note:
        summary["generation_note"] = media.note
    return summary
