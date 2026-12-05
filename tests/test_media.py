"""Image and video generation against the documented xAI request shapes.

These tests never call the network. A scripted transport stands in for HTTP.
"""

import base64
import json
import os
import subprocess
import sys
import unittest
import unittest.mock
from pathlib import Path
from tempfile import TemporaryDirectory

from shotwright.jobs import plan_job, references_from_specs
from shotwright.mcp_server import handle
from shotwright.xai_media import hero_shot, render_workflow, video_request

PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xf0"
    b"\x1f\x00\x05\xfe\x02\xfe\xa7\x9d\x81\x00\x00\x00\x00IEND\xaeB`\x82"
)
ROOT = Path(__file__).resolve().parents[1]
SECRET = "sk-test-secret-should-not-leak"
IMAGE_FIELDS = {"model", "prompt", "n", "aspect_ratio", "resolution", "quality", "response_format"}
EDIT_FIELDS = {"model", "prompt", "image", "images", "aspect_ratio", "resolution", "quality", "response_format"}
VIDEO_FIELDS = {"model", "prompt", "duration", "aspect_ratio", "resolution", "image", "reference_images"}


class Scripted:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url, dict(headers), body))
        if not self.responses:
            raise AssertionError(f"unexpected {method} {url}")
        status, payload = self.responses.pop(0)
        if isinstance(payload, dict):
            payload = json.dumps(payload).encode("utf-8")
        return status, payload


def _plan(folder: Path):
    image = folder / "cup.png"
    image.write_bytes(PNG)
    workflow, written = plan_job(
        "做一个 12 秒的陶瓷杯短片",
        references_from_specs([(str(image), "product")]),
        duration_override=12,
        language="zh",
        provider="local",
        output_dir=folder / "plan",
    )
    shot = hero_shot(workflow)
    shot.duration = 4
    workflow.shots = [shot]
    return workflow, written


class MediaTests(unittest.TestCase):
    def test_no_key_does_not_call_the_api(self):
        with TemporaryDirectory() as directory:
            workflow, _written = _plan(Path(directory))
            transport = Scripted([])
            with unittest.mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("XAI_API_KEY", None)
                os.environ.pop("GROK_API_KEY", None)
                report = render_workflow(
                    workflow,
                    generate="both",
                    output_dir=Path(directory) / "out",
                    transport=transport,
                )
        self.assertFalse(report.rendered)
        self.assertFalse(report.image_rendered)
        self.assertFalse(report.video_rendered)
        self.assertEqual(report.status, "failed")
        self.assertIn("XAI_API_KEY", report.error)
        self.assertIn("GROK_API_KEY", report.error)
        self.assertEqual(transport.calls, [])
        self.assertEqual(len(workflow.shots), 1)

    def test_mocked_image_edit_writes_a_file_and_matches_the_docs(self):
        with TemporaryDirectory() as directory:
            workflow, _written = _plan(Path(directory))
            encoded = base64.b64encode(PNG).decode("ascii")
            transport = Scripted([(200, {"data": [{"b64_json": encoded, "mime_type": "image/png"}]})])
            with unittest.mock.patch.dict(os.environ, {"XAI_API_KEY": SECRET, "GROK_API_KEY": ""}, clear=False):
                os.environ.pop("GROK_API_KEY", None)
                report = render_workflow(
                    workflow,
                    generate="images",
                    output_dir=Path(directory) / "out",
                    transport=transport,
                )
            self.assertTrue(report.rendered)
            self.assertTrue(report.image_rendered)
            self.assertFalse(report.video_rendered)
            self.assertEqual(report.status, "succeeded")
            saved = Path(report.files[0].path)
            self.assertEqual(saved.read_bytes(), PNG)
            self.assertIn("没有视频文件", report.note)
            method, url, headers, raw = transport.calls[0]
            body = json.loads(raw)
        self.assertEqual(method, "POST")
        self.assertTrue(url.endswith("/images/edits"))
        self.assertTrue(set(body) <= EDIT_FIELDS)
        self.assertEqual(body["model"], "grok-imagine-image-2.0")
        self.assertEqual(body["response_format"], "b64_json")
        self.assertEqual(body["aspect_ratio"], "16:9")
        self.assertEqual(body["resolution"], "1k")
        self.assertEqual(body["quality"], "low")
        self.assertNotIn("n", body)
        self.assertEqual(body["image"]["type"], "image_url")
        self.assertTrue(body["image"]["url"].startswith("data:image/png;base64,"))
        self.assertIn("<IMAGE_0>", body["prompt"])
        self.assertIn("不要重新设计", body["prompt"])
        self.assertEqual(headers["Authorization"], f"Bearer {SECRET}")
        self.assertNotIn(SECRET, raw.decode("utf-8"))

    def test_mocked_text_image_uses_generations(self):
        with TemporaryDirectory() as directory:
            workflow, _written = _plan(Path(directory))
            workflow.references = []
            workflow.shots[0].reference_ids = []
            workflow.shots[0].image_prompt = "A ceramic cup on a wooden table"
            encoded = base64.b64encode(PNG).decode("ascii")
            transport = Scripted([(200, {"data": [{"b64_json": encoded}]})])
            with unittest.mock.patch.dict(os.environ, {"GROK_API_KEY": SECRET}, clear=False):
                os.environ.pop("XAI_API_KEY", None)
                report = render_workflow(
                    workflow,
                    generate="images",
                    output_dir=Path(directory) / "out",
                    transport=transport,
                )
            body = json.loads(transport.calls[0][3])
        self.assertTrue(report.rendered)
        self.assertTrue(transport.calls[0][1].endswith("/images/generations"))
        self.assertTrue(set(body) <= IMAGE_FIELDS)
        self.assertEqual(body["n"], 1)
        self.assertEqual(body["model"], "grok-imagine-image-2.0")
        self.assertNotIn("image", body)

    def test_mocked_video_poll_saves_a_clip_for_the_product_shot(self):
        with TemporaryDirectory() as directory:
            workflow, _written = _plan(Path(directory))
            video = b"fake-mp4-bytes"
            transport = Scripted(
                [
                    (200, {"request_id": "req-1"}),
                    (
                        200,
                        {
                            "status": "done",
                            "video": {
                                "url": "https://vidgen.x.ai/example/video.mp4",
                                "duration": 4,
                                "respect_moderation": True,
                            },
                            "model": "grok-imagine-video-1.5",
                        },
                    ),
                    (200, video),
                ]
            )
            with unittest.mock.patch.dict(os.environ, {"XAI_API_KEY": SECRET}, clear=False):
                os.environ.pop("GROK_API_KEY", None)
                report = render_workflow(
                    workflow,
                    generate="video",
                    output_dir=Path(directory) / "out",
                    transport=transport,
                )
            self.assertTrue(report.rendered)
            self.assertTrue(report.video_rendered)
            self.assertFalse(report.image_rendered)
            self.assertIn("不是把全部分镜剪成的成片", report.note)
            saved = next(item for item in report.files if item.kind == "video")
            self.assertEqual(Path(saved.path).read_bytes(), video)
            post, poll, download = transport.calls
            body = json.loads(post[3])
        self.assertEqual(post[0], "POST")
        self.assertTrue(post[1].endswith("/videos/generations"))
        self.assertTrue(set(body) <= VIDEO_FIELDS)
        self.assertEqual(body["model"], "grok-imagine-video-1.5")
        self.assertEqual(body["duration"], 4)
        self.assertEqual(body["resolution"], "480p")
        self.assertEqual(body["aspect_ratio"], "16:9")
        self.assertEqual(body["reference_images"], [{"url": body["reference_images"][0]["url"]}])
        self.assertTrue(body["reference_images"][0]["url"].startswith("data:image/png;base64,"))
        self.assertNotIn("image", body)
        self.assertIn("<IMAGE_0>", body["prompt"])
        self.assertIn("不要重新设计", body["prompt"])
        self.assertNotIn(SECRET, post[3].decode("utf-8"))
        self.assertEqual(post[2]["Authorization"], f"Bearer {SECRET}")
        self.assertTrue(poll[1].endswith("/videos/req-1"))
        self.assertEqual(poll[2]["Authorization"], f"Bearer {SECRET}")
        self.assertEqual(download[1], "https://vidgen.x.ai/example/video.mp4")
        self.assertEqual(download[2], {})

    def test_images_and_video_pin_the_saved_still(self):
        with TemporaryDirectory() as directory:
            workflow, written = _plan(Path(directory))
            encoded = base64.b64encode(PNG).decode("ascii")
            transport = Scripted(
                [
                    (200, {"data": [{"b64_json": encoded, "mime_type": "image/png"}]}),
                    (200, {"request_id": "req-2"}),
                    (
                        200,
                        {
                            "status": "done",
                            "video": {"url": "https://vidgen.x.ai/example/both.mp4", "duration": 4},
                        },
                    ),
                    (200, b"clip"),
                ]
            )
            with unittest.mock.patch.dict(os.environ, {"XAI_API_KEY": SECRET}, clear=False):
                report = render_workflow(workflow, generate="both", output_dir=written, transport=transport)
            video_body = json.loads(transport.calls[1][3])
        self.assertTrue(report.rendered)
        self.assertTrue(report.image_rendered)
        self.assertTrue(report.video_rendered)
        self.assertIn("image", video_body)
        self.assertTrue(video_body["image"]["url"].startswith("data:image/png;base64,"))
        self.assertIn("reference_images", video_body)
        self.assertEqual(video_body["resolution"], "480p")
        self.assertTrue(set(video_body) <= VIDEO_FIELDS)

    def test_reference_video_does_not_request_1080p(self):
        with TemporaryDirectory() as directory:
            workflow, _written = _plan(Path(directory))
            shot = workflow.shots[0]
            refs = [ref for ref in workflow.references if ref.id in shot.reference_ids]
            with unittest.mock.patch.dict(os.environ, {"GROK_VIDEO_RESOLUTION": "1080p"}, clear=False):
                body = video_request("hold the cup", refs, model="grok-imagine-video-1.5", duration=4, still=None)
        self.assertEqual(body["resolution"], "720p")
        self.assertIn("reference_images", body)

    def test_mocked_failure_keeps_the_plan_and_does_not_render(self):
        with TemporaryDirectory() as directory:
            workflow, written = _plan(Path(directory))
            original = workflow.shots[0].image_prompt
            transport = Scripted([(400, {"error": {"message": f"bad request {SECRET}"}})])
            with unittest.mock.patch.dict(os.environ, {"XAI_API_KEY": SECRET}, clear=False):
                report = render_workflow(
                    workflow,
                    generate="images",
                    output_dir=written,
                    transport=transport,
                )
            self.assertFalse(report.rendered)
            self.assertEqual(report.status, "failed")
            self.assertNotIn(SECRET, report.error)
            self.assertIn("***", report.error)
            self.assertEqual(workflow.shots[0].image_prompt, original)
            self.assertFalse(list((written / "media").glob("shot-*")))

    def test_video_failure_status_does_not_render(self):
        with TemporaryDirectory() as directory:
            workflow, written = _plan(Path(directory))
            transport = Scripted(
                [
                    (200, {"request_id": "req-9"}),
                    (200, {"status": "failed", "error": {"message": "generation failed"}}),
                ]
            )
            with unittest.mock.patch.dict(os.environ, {"XAI_API_KEY": SECRET}, clear=False):
                report = render_workflow(
                    workflow,
                    generate="video",
                    output_dir=written,
                    transport=transport,
                )
        self.assertFalse(report.rendered)
        self.assertFalse(report.video_rendered)
        self.assertEqual(report.status, "failed")
        self.assertIn("generation failed", report.error)
        self.assertFalse(list((written / "media").glob("*.mp4")))

    def test_cli_and_mcp_without_a_key_report_the_error(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            env = os.environ.copy()
            env.pop("XAI_API_KEY", None)
            env.pop("GROK_API_KEY", None)
            out = folder / "out"
            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "shotwright",
                    "plan",
                    "--idea",
                    "一条关于杯子的短片",
                    "--provider",
                    "local",
                    "--generate",
                    "images",
                    "--out",
                    str(out),
                ],
                text=True,
                capture_output=True,
                cwd=ROOT,
                env=env,
                timeout=30,
                check=False,
            )
            self.assertEqual(completed.returncode, 1, completed.stderr)
            self.assertIn("rendered: false", completed.stdout)
            self.assertIn("video_rendered: false", completed.stdout)
            self.assertIn("XAI_API_KEY", completed.stderr)
            self.assertTrue((out / "workflow.json").is_file())
            self.assertFalse(list((out / "media").glob("shot-*")))
            self.assertNotIn(SECRET, completed.stdout + completed.stderr)

            with unittest.mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("XAI_API_KEY", None)
                os.environ.pop("GROK_API_KEY", None)
                result = handle(
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "tools/call",
                        "params": {
                            "name": "plan_film",
                            "arguments": {
                                "idea": "一条关于杯子的短片",
                                "provider": "local",
                                "generate": "video",
                                "output_dir": str(folder / "mcp"),
                            },
                        },
                    }
                )
            self.assertTrue((folder / "mcp" / "script.md").is_file())
        payload = result["result"]["structuredContent"]
        self.assertTrue(result["result"]["isError"])
        self.assertFalse(payload["rendered"])
        self.assertFalse(payload["video_rendered"])
        self.assertEqual(payload["generation_status"], "failed")
        self.assertIn("XAI_API_KEY", payload["message"])
        self.assertIn("workflow", payload)


if __name__ == "__main__":
    unittest.main()
