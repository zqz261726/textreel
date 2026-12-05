"""Call the official xAI image and video APIs.

Shapes follow the current docs, not a guessed SDK:

- Image generation: POST /v1/images/generations
  https://docs.x.ai/developers/model-capabilities/images/generation
- Image edit with references: POST /v1/images/edits
  https://docs.x.ai/developers/model-capabilities/images/generation
  (editing section) and
  https://docs.x.ai/developers/model-capabilities/imagine/files/inputs
- Video: POST /v1/videos/generations, then GET /v1/videos/{request_id}
  https://docs.x.ai/developers/model-capabilities/video/generation
- Image-to-video uses ``image.url``:
  https://docs.x.ai/developers/model-capabilities/video/image-to-video
- Reference-to-video uses ``reference_images`` and ``<IMAGE_n>``:
  https://docs.x.ai/developers/model-capabilities/video/reference-to-video

The key is sent only as ``Authorization: Bearer``. It is never written into
the JSON body, a file, or an error string.
"""

from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

from shotwright.engine import detect_language
from shotwright.keys import planning_api_key, redact
from shotwright.models import MediaFile, MediaReport, ReferenceImage, Shot, Workflow

IMAGE_MODEL = "grok-imagine-image-2.0"
VIDEO_MODEL = "grok-imagine-video-1.5"
LIVE_VIDEO_MODEL = "grok-imagine-video-1.5-lite"
LIVE_IMAGE_PROMPT = "A single ceramic cup on a wooden table, soft daylight, no text"
LIVE_VIDEO_PROMPT = "A ceramic cup on a wooden table. The curtain behind it moves slightly. Camera locked. No text."
LIVE_VIDEO_SECONDS = 1
IMAGE_ASPECTS = {
    "1:1",
    "16:9",
    "9:16",
    "4:3",
    "3:4",
    "3:2",
    "2:3",
    "2:1",
    "1:2",
    "19.5:9",
    "9:19.5",
    "20:9",
    "9:20",
    "21:9",
    "5:2",
    "auto",
}
VIDEO_ASPECTS = {"1:1", "16:9", "9:16", "4:3", "3:4", "3:2", "2:3", "21:9", "5:2"}
IMAGE_RESOLUTIONS = {"1k", "2k"}
VIDEO_RESOLUTIONS = {"480p", "720p", "1080p"}
QUALITIES = {"low", "medium", "auto"}
GENERATE_MODES = {"none", "images", "video", "both"}
IMAGE_REFERENCE_LIMIT = 5
VIDEO_REFERENCE_LIMIT = 14
ROLE_PRIORITY = {"product": 0, "character": 1, "scene": 2, "style": 3, "other": 4, "auto": 5}

Transport = Callable[[str, str, dict[str, str], bytes | None], tuple[int, bytes]]


def media_models() -> tuple[str, str]:
    image = (os.getenv("GROK_IMAGE_MODEL") or IMAGE_MODEL).strip()
    video = (os.getenv("GROK_VIDEO_MODEL") or VIDEO_MODEL).strip()
    return image, video


def render_workflow(
    workflow: Workflow,
    *,
    generate: str,
    output_dir: Path,
    transport: Transport | None = None,
    sleep: Callable[[float], None] | None = None,
    clock: Callable[[], float] | None = None,
    timeout_seconds: float = 180,
    poll_interval: float = 5,
) -> MediaReport:
    """Plan stays on ``workflow``. This only adds files when the APIs succeed."""
    mode = generate or "none"
    if mode not in GENERATE_MODES:
        raise ValueError("generate must be none, images, video, or both")
    if mode == "none":
        return MediaReport(requested="none", status="not_requested")

    lang = _language(workflow)
    report = MediaReport(requested=mode)
    key = planning_api_key()
    if not key:
        report.status = "failed"
        report.error = _no_key_message(lang)
        report.note = report.error
        return report

    want_images = mode in {"images", "both"}
    want_video = mode in {"video", "both"}
    caller = transport or urllib_transport
    pause = sleep or time.sleep
    now = clock or time.monotonic
    base = (os.getenv("GROK_BASE_URL") or "https://api.x.ai/v1").rstrip("/")
    image_model, video_model = media_models()
    media_dir = output_dir / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    stills: dict[int, Path] = {}

    if want_images:
        for shot in workflow.shots:
            try:
                path = _generate_shot_image(
                    workflow,
                    shot,
                    media_dir=media_dir,
                    base=base,
                    model=image_model,
                    key=key,
                    caller=caller,
                )
            except MediaCallError as exc:
                errors.append(f"shot {shot.id} image: {exc}")
                continue
            stills[shot.id] = path
            report.files.append(
                MediaFile(kind="image", path=str(path), shot_id=shot.id, provider="grok-image", model=image_model)
            )

    if want_video:
        shot = hero_shot(workflow)
        try:
            path, seconds = _generate_shot_video(
                workflow,
                shot,
                still=stills.get(shot.id),
                media_dir=media_dir,
                base=base,
                model=video_model,
                key=key,
                caller=caller,
                pause=pause,
                now=now,
                timeout_seconds=timeout_seconds,
                poll_interval=poll_interval,
            )
        except MediaCallError as exc:
            errors.append(f"shot {shot.id} video: {exc}")
        else:
            report.files.append(
                MediaFile(kind="video", path=str(path), shot_id=shot.id, provider="grok-video", model=video_model)
            )
            report.video_rendered = True
            report.note = _video_saved_note(lang, shot.id, seconds)

    images_wanted = want_images
    images_complete = (not images_wanted) or (
        len([item for item in report.files if item.kind == "image"]) == len(workflow.shots) and len(workflow.shots) > 0
    )
    video_complete = (not want_video) or report.video_rendered
    report.image_rendered = bool(want_images and images_complete)
    report.rendered = images_complete and video_complete
    if report.rendered:
        report.status = "succeeded"
    elif report.files:
        report.status = "partial"
    else:
        report.status = "failed"
    report.error = redact(" ".join(errors))
    report.note = _status_note(lang, report, want_images, want_video)
    _write_manifest(media_dir, report)
    return report


class MediaCallError(Exception):
    """A generation call failed. The message has already had the key removed."""


def hero_shot(workflow: Workflow) -> Shot:
    """The shot a single clip should follow. One clip is not the whole film."""
    for shot in workflow.shots:
        usage = f"{shot.reference_usage} {shot.image_prompt}"
        if "不要重新设计" in usage or "Do not redesign" in usage:
            return shot
    by_id = {ref.id: ref for ref in workflow.references}
    for shot in workflow.shots:
        if any(by_id.get(ref_id) and by_id[ref_id].role == "product" for ref_id in shot.reference_ids):
            return shot
    if len(workflow.shots) > 1:
        return workflow.shots[1]
    return workflow.shots[0]


def image_request(
    prompt: str,
    references: list[ReferenceImage],
    *,
    model: str,
    quality: str | None = None,
    resolution: str | None = None,
    aspect_ratio: str | None = None,
) -> tuple[str, dict]:
    """Return ``(path, body)`` for either generations or edits."""
    quality = _pinned(quality, "GROK_IMAGE_QUALITY", "low", QUALITIES)
    resolution = _pinned(resolution, "GROK_IMAGE_RESOLUTION", "1k", IMAGE_RESOLUTIONS)
    aspect = _pinned(aspect_ratio, "GROK_IMAGE_ASPECT_RATIO", "16:9", IMAGE_ASPECTS)
    body: dict = {
        "model": model,
        "prompt": prompt,
        "aspect_ratio": aspect,
        "resolution": resolution,
        "quality": quality,
        "response_format": "b64_json",
    }
    kept, _dropped = _limit_references(references, IMAGE_REFERENCE_LIMIT)
    if not kept:
        body["n"] = 1
        return "/images/generations", body
    uris = [_data_uri(ref) for ref in kept]
    if len(uris) == 1:
        body["image"] = {"url": uris[0], "type": "image_url"}
    else:
        body["images"] = [{"url": uri} for uri in uris]
    return "/images/edits", body


def video_request(
    prompt: str,
    references: list[ReferenceImage],
    *,
    model: str,
    duration: int,
    still: Path | None,
    resolution: str | None = None,
    aspect_ratio: str | None = None,
) -> dict:
    """Body for POST /v1/videos/generations."""
    kept, _dropped = _limit_references(references, VIDEO_REFERENCE_LIMIT)
    resolution = _pinned(resolution, "GROK_VIDEO_RESOLUTION", "480p", VIDEO_RESOLUTIONS)
    if kept and resolution == "1080p":
        # Reference-to-video on grok-imagine-video-1.5 stops at 720p.
        resolution = "720p"
    seconds = _video_duration(duration, model=model, has_references=bool(kept))
    body: dict = {
        "model": model,
        "prompt": prompt,
        "duration": seconds,
        "resolution": resolution,
    }
    if still is not None:
        mime = "image/jpeg" if still.suffix.lower() in {".jpg", ".jpeg"} else "image/png"
        body["image"] = {"url": _data_uri_path(still, mime)}
    if kept:
        body["reference_images"] = [{"url": _data_uri(ref)} for ref in kept]
        body["aspect_ratio"] = _pinned(aspect_ratio, "GROK_VIDEO_ASPECT_RATIO", "16:9", VIDEO_ASPECTS)
    elif still is None:
        body["aspect_ratio"] = _pinned(aspect_ratio, "GROK_VIDEO_ASPECT_RATIO", "16:9", VIDEO_ASPECTS)
    return body


def key_source_name() -> str:
    """Which environment variable supplied the key. Never the key itself."""
    planning_api_key()
    if os.getenv("XAI_API_KEY", "").strip():
        return "XAI_API_KEY"
    if os.getenv("GROK_API_KEY", "").strip():
        return "GROK_API_KEY"
    return ""


def run_live_probe(
    output_dir: Path,
    *,
    image: bool = True,
    video: bool = True,
    transport: Transport | None = None,
    sleep: Callable[[float], None] | None = None,
    clock: Callable[[], float] | None = None,
    timeout_seconds: float = 300,
    poll_interval: float = 5,
) -> dict:
    """One cheap image and/or a 1-second video. The key stays in the header.

    Image settings are pinned to ``quality=low`` and ``resolution=1k``.
    Video uses ``grok-imagine-video-1.5-lite`` at ``480p`` for 1 second, the
    lowest documented duration and the lower-priced video model.
    """
    if not image and not video:
        raise ValueError("live probe needs an image, a video, or both")
    output_dir.mkdir(parents=True, exist_ok=True)
    source = key_source_name()
    report: dict = {
        "key_source": source,
        "rendered": False,
        "image_rendered": False,
        "video_rendered": False,
        "image_path": "",
        "video_path": "",
        "image_model": IMAGE_MODEL,
        "video_model": LIVE_VIDEO_MODEL,
        "video_seconds": LIVE_VIDEO_SECONDS,
        "error": "",
    }
    key = planning_api_key()
    if not key:
        report["error"] = (
            "Set XAI_API_KEY or GROK_API_KEY in the environment. "
            "The live test does not read a key from arguments or files you pass on the command line."
        )
        _write_probe_manifest(output_dir, report)
        return report

    caller = transport or urllib_transport
    pause = sleep or time.sleep
    now = clock or time.monotonic
    base = (os.getenv("GROK_BASE_URL") or "https://api.x.ai/v1").rstrip("/")
    errors: list[str] = []

    if image:
        try:
            path, body = image_request(
                LIVE_IMAGE_PROMPT,
                [],
                model=IMAGE_MODEL,
                quality="low",
                resolution="1k",
                aspect_ratio="1:1",
            )
            status, payload = _post_json(caller, f"{base}{path}", key, body)
            if status >= 400:
                raise MediaCallError(_http_error(status, payload))
            data = _json_object(payload)
            if "data" not in data and data.get("request_id"):
                data = _poll_image(caller, base, key, str(data["request_id"]))
            raw, suffix = _decode_image(_first_image(data), caller)
            destination = output_dir / f"live-image{suffix}"
            destination.write_bytes(raw)
            report["image_path"] = str(destination)
            report["image_rendered"] = True
        except MediaCallError as exc:
            errors.append(f"image: {exc}")

    if video:
        try:
            body = video_request(
                LIVE_VIDEO_PROMPT,
                [],
                model=LIVE_VIDEO_MODEL,
                duration=LIVE_VIDEO_SECONDS,
                still=None,
                resolution="480p",
                aspect_ratio="16:9",
            )
            status, payload = _post_json(caller, f"{base}/videos/generations", key, body)
            if status >= 400:
                raise MediaCallError(_http_error(status, payload))
            started = _json_object(payload)
            request_id = started.get("request_id")
            if not isinstance(request_id, str) or not request_id:
                raise MediaCallError("video response did not include request_id")
            file_body, seconds = _await_video(
                caller,
                base,
                key,
                request_id,
                pause=pause,
                now=now,
                timeout_seconds=timeout_seconds,
                poll_interval=poll_interval,
                fallback_seconds=body["duration"],
            )
            destination = output_dir / "live-video.mp4"
            destination.write_bytes(file_body)
            report["video_path"] = str(destination)
            report["video_seconds"] = seconds
            report["video_rendered"] = True
        except MediaCallError as exc:
            errors.append(f"video: {exc}")

    report["error"] = redact(" ".join(errors))
    report["rendered"] = (not image or report["image_rendered"]) and (not video or report["video_rendered"])
    _write_probe_manifest(output_dir, report)
    return report


def _write_probe_manifest(output_dir: Path, report: dict) -> None:
    text = json.dumps(report, indent=2) + "\n"
    (output_dir / "manifest.json").write_text(redact(text), encoding="utf-8")


def bind_prompt(base: str, references: list[ReferenceImage], *, limit: int) -> str:
    kept, dropped = _limit_references(references, limit)
    if not kept:
        return base
    lang = "zh" if detect_language(base) == "zh" else "en"
    lines = [_role_sentence(index, ref, lang) for index, ref in enumerate(kept)]
    if dropped:
        if lang == "zh":
            lines.append(f"接口最多接受 {limit} 张参考图，其余文件没有放进这次请求。")
        else:
            lines.append(f"This request keeps {limit} reference images. The rest were left out.")
    lines.append(base)
    return "\n".join(lines)


def urllib_transport(method: str, url: str, headers: dict[str, str], body: bytes | None) -> tuple[int, bytes]:
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        payload = exc.read()
        return exc.code, payload


def _generate_shot_image(
    workflow: Workflow,
    shot: Shot,
    *,
    media_dir: Path,
    base: str,
    model: str,
    key: str,
    caller: Transport,
) -> Path:
    refs = _shot_references(workflow, shot)
    prompt = bind_prompt(shot.image_prompt, refs, limit=IMAGE_REFERENCE_LIMIT)
    path, body = image_request(prompt, refs, model=model)
    status, payload = _post_json(caller, f"{base}{path}", key, body)
    if status >= 400:
        raise MediaCallError(_http_error(status, payload))
    data = _json_object(payload)
    if "data" not in data and data.get("request_id"):
        data = _poll_image(caller, base, key, str(data["request_id"]))
    image = _first_image(data)
    raw, suffix = _decode_image(image, caller)
    destination = media_dir / f"shot-{shot.id:02d}{suffix}"
    destination.write_bytes(raw)
    return destination


def _generate_shot_video(
    workflow: Workflow,
    shot: Shot,
    *,
    still: Path | None,
    media_dir: Path,
    base: str,
    model: str,
    key: str,
    caller: Transport,
    pause: Callable[[float], None],
    now: Callable[[], float],
    timeout_seconds: float,
    poll_interval: float,
) -> tuple[Path, int]:
    refs = _shot_references(workflow, shot)
    prompt = bind_prompt(shot.video_prompt, refs, limit=VIDEO_REFERENCE_LIMIT)
    duration = int(round(shot.duration))
    body = video_request(prompt, refs, model=model, duration=duration, still=still if still and still.is_file() else None)
    status, payload = _post_json(caller, f"{base}/videos/generations", key, body)
    if status >= 400:
        raise MediaCallError(_http_error(status, payload))
    started = _json_object(payload)
    request_id = started.get("request_id")
    if not isinstance(request_id, str) or not request_id:
        raise MediaCallError("video response did not include request_id")
    file_body, saved_seconds = _await_video(
        caller,
        base,
        key,
        request_id,
        pause=pause,
        now=now,
        timeout_seconds=timeout_seconds,
        poll_interval=poll_interval,
        fallback_seconds=body["duration"],
    )
    destination = media_dir / f"shot-{shot.id:02d}.mp4"
    destination.write_bytes(file_body)
    return destination, saved_seconds


def _await_video(
    caller: Transport,
    base: str,
    key: str,
    request_id: str,
    *,
    pause: Callable[[float], None],
    now: Callable[[], float],
    timeout_seconds: float,
    poll_interval: float,
    fallback_seconds: int,
) -> tuple[bytes, int]:
    deadline = now() + timeout_seconds
    while True:
        polled, poll_body = caller(
            "GET",
            f"{base}/videos/{request_id}",
            {"Authorization": f"Bearer {key}"},
            None,
        )
        if polled >= 400:
            raise MediaCallError(_http_error(polled, poll_body))
        result = _json_object(poll_body)
        state = result.get("status")
        if state == "done":
            video = result.get("video") if isinstance(result.get("video"), dict) else {}
            if video.get("respect_moderation") is False:
                raise MediaCallError("video was filtered by moderation")
            url = video.get("url")
            if not isinstance(url, str) or not url.startswith("https://"):
                raise MediaCallError("video response did not include an https url")
            file_status, file_body = caller("GET", url, {}, None)
            if file_status >= 400 or not file_body:
                raise MediaCallError(_http_error(file_status, file_body))
            seconds = video.get("duration")
            saved_seconds = int(seconds) if isinstance(seconds, int) else fallback_seconds
            return file_body, saved_seconds
        if state in {"failed", "expired"}:
            raise MediaCallError(_failure_message(result))
        if now() >= deadline:
            raise MediaCallError("video generation timed out before a file was ready")
        pause(poll_interval)


def _poll_image(caller: Transport, base: str, key: str, request_id: str) -> dict:
    """Deferred image results use GET /v1/images/{request_id}."""
    status, payload = caller(
        "GET",
        f"{base}/images/{request_id}",
        {"Authorization": f"Bearer {key}"},
        None,
    )
    if status >= 400:
        raise MediaCallError(_http_error(status, payload))
    data = _json_object(payload)
    state = data.get("status")
    if state == "failed":
        raise MediaCallError(_failure_message(data))
    if state not in {None, "done"} or "data" not in data:
        raise MediaCallError("image generation did not finish in the response")
    return data


def _post_json(caller: Transport, url: str, key: str, body: dict) -> tuple[int, bytes]:
    encoded = json.dumps(body).encode("utf-8")
    if key.encode("utf-8") in encoded:
        raise MediaCallError("refusing to send the API key in the request body")
    return caller(
        "POST",
        url,
        {"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        encoded,
    )


def _shot_references(workflow: Workflow, shot: Shot) -> list[ReferenceImage]:
    by_id = {ref.id: ref for ref in workflow.references}
    return [by_id[ref_id] for ref_id in shot.reference_ids if ref_id in by_id]


def _limit_references(references: list[ReferenceImage], limit: int) -> tuple[list[ReferenceImage], int]:
    if len(references) <= limit:
        return list(references), 0
    indexed = list(enumerate(references))
    indexed.sort(key=lambda item: (ROLE_PRIORITY.get(item[1].role, 9), item[0]))
    kept_indexes = sorted(index for index, _ref in indexed[:limit])
    return [references[index] for index in kept_indexes], len(references) - limit


def _role_sentence(index: int, ref: ReferenceImage, lang: str) -> str:
    name = ref.filename
    if lang == "zh":
        sentences = {
            "product": f"<IMAGE_{index}>（{name}）是产品。外形、比例、颜色、材质和标志都与该图一致，不要重新设计。",
            "character": f"<IMAGE_{index}>（{name}）是出演的人。不要换成另一个人。",
            "style": f"<IMAGE_{index}>（{name}）只提供色调、对比和质感。不要把这张图里的物体搬进画面。",
            "scene": f"<IMAGE_{index}>（{name}）是场景。",
        }
        return sentences.get(ref.role, f"<IMAGE_{index}>（{name}）是参考图。")
    sentences = {
        "product": (
            f"<IMAGE_{index}> ({name}) is the product. "
            "Match its shape, proportion, color, material, and marks. Do not redesign it."
        ),
        "character": f"<IMAGE_{index}> ({name}) is the person performing the action. Do not replace them.",
        "style": (
            f"<IMAGE_{index}> ({name}) provides only grade, contrast, and texture. "
            "Do not copy objects out of it."
        ),
        "scene": f"<IMAGE_{index}> ({name}) is the place.",
    }
    return sentences.get(ref.role, f"<IMAGE_{index}> ({name}) is a reference image.")


def _data_uri(ref: ReferenceImage) -> str:
    path = Path(ref.path)
    if not path.is_file():
        raise MediaCallError(f"reference image not found: {ref.filename}")
    return _data_uri_path(path, ref.mime_type or "image/png")


def _data_uri_path(path: Path, mime: str) -> str:
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def _decode_image(image: dict, caller: Transport) -> tuple[bytes, str]:
    if isinstance(image.get("b64_json"), str) and image["b64_json"]:
        raw = base64.b64decode(image["b64_json"])
        return raw, _suffix_for(image.get("mime_type"), raw)
    url = image.get("url")
    if isinstance(url, str) and url.startswith("https://"):
        status, body = caller("GET", url, {}, None)
        if status >= 400 or not body:
            raise MediaCallError(_http_error(status, body))
        return body, _suffix_for(image.get("mime_type"), body)
    raise MediaCallError("image response did not include b64_json or an https url")


def _suffix_for(mime: object, raw: bytes) -> str:
    if mime == "image/png" or raw.startswith(b"\x89PNG"):
        return ".png"
    if mime == "image/webp" or raw.startswith(b"RIFF"):
        return ".webp"
    return ".jpg"


def _first_image(data: dict) -> dict:
    images = data.get("data")
    if not isinstance(images, list) or not images or not isinstance(images[0], dict):
        raise MediaCallError("image response did not include data")
    return images[0]


def _json_object(payload: bytes) -> dict:
    try:
        data = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MediaCallError("response was not JSON") from exc
    if not isinstance(data, dict):
        raise MediaCallError("response was not a JSON object")
    return data


def _http_error(status: int, payload: bytes) -> str:
    text = payload.decode("utf-8", errors="replace")[:500]
    return redact(f"HTTP {status}: {text}")


def _failure_message(result: dict) -> str:
    error = result.get("error")
    if isinstance(error, dict) and error.get("message"):
        return redact(str(error["message"]))
    return redact(f"generation status {result.get('status')}")


def _video_duration(seconds: int, *, model: str, has_references: bool) -> int:
    limit = 15
    if has_references and "1.5" not in model:
        limit = 10
    return max(1, min(int(seconds), limit))


def _choice(env_name: str, default: str, allowed: set[str]) -> str:
    value = (os.getenv(env_name) or default).strip()
    if value not in allowed:
        raise MediaCallError(f"{env_name} must be one of {', '.join(sorted(allowed))}")
    return value


def _pinned(explicit: str | None, env_name: str, default: str, allowed: set[str]) -> str:
    if explicit is None:
        return _choice(env_name, default, allowed)
    if explicit not in allowed:
        raise MediaCallError(f"{env_name} must be one of {', '.join(sorted(allowed))}")
    return explicit


def _language(workflow: Workflow) -> str:
    sample = workflow.shots[0].image_prompt if workflow.shots else workflow.title
    return "zh" if detect_language(sample) == "zh" else "en"


def _no_key_message(lang: str) -> str:
    if lang == "zh":
        return "生成图像或视频需要 XAI_API_KEY 或 GROK_API_KEY。计划已保留。没有发起图像或视频请求，也没有渲染。"
    return (
        "Image and video generation need XAI_API_KEY or GROK_API_KEY. "
        "The plan was kept. No image or video request was sent, and nothing was rendered."
    )


def _video_saved_note(lang: str, shot_id: int, seconds: int) -> str:
    if lang == "zh":
        return f"已保存镜头 {shot_id} 的视频（{seconds} 秒）。其余镜头没有渲染成视频。这不是把全部分镜剪成的成片。"
    return (
        f"Saved a video for shot {shot_id} ({seconds} seconds). "
        "The other shots were not rendered as video. This is not a cut of the full storyboard."
    )


def _status_note(lang: str, report: MediaReport, want_images: bool, want_video: bool) -> str:
    image_count = len([item for item in report.files if item.kind == "image"])
    video = next((item for item in report.files if item.kind == "video"), None)
    if lang == "zh":
        parts = []
        if want_images and report.image_rendered:
            parts.append(f"已保存 {image_count} 张图像。")
        elif want_images and image_count:
            parts.append(f"只保存了 {image_count} 张图像，不是全部镜头。")
        elif want_images:
            parts.append("没有保存图像。")
        if video is not None:
            parts.append(report.note or "已保存一段视频。它不是把全部分镜剪成的成片。")
        elif want_video:
            parts.append("没有保存视频文件。")
        if not report.rendered:
            parts.append("计划仍在。不要把计划当成已经生成的视频。")
            if report.error:
                parts.append(report.error)
        elif want_images and not want_video:
            parts.append("没有视频文件。")
        return "".join(parts)
    parts = []
    if want_images and report.image_rendered:
        parts.append(f"Saved {image_count} image(s).")
    elif want_images and image_count:
        parts.append(f"Saved {image_count} image(s), not one for every shot.")
    elif want_images:
        parts.append("No image file was saved.")
    if video is not None:
        parts.append(report.note or "Saved one video clip. It is not a cut of the full storyboard.")
    elif want_video:
        parts.append("No video file was saved.")
    if not report.rendered:
        parts.append("The plan was kept. Do not treat the plan as a finished video.")
        if report.error:
            parts.append(report.error)
    elif want_images and not want_video:
        parts.append("No video file was saved.")
    return " ".join(parts)


def _write_manifest(media_dir: Path, report: MediaReport) -> None:
    (media_dir / "manifest.json").write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")
