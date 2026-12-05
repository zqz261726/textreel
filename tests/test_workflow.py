"""本地规划器和预留 Grok 请求的行为测试。"""

import base64
import json
import unittest
import urllib.error
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from agent import VideoAgent, build_local_workflow, fill, save_reference_file
from models import ReferenceImage
from prompts import PROMPT_USER, SCRIPT_SYSTEM, WORKFLOW_USER

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def _ref(directory: Path, filename: str, role: str, existing: list[str]) -> ReferenceImage:
    return save_reference_file(
        directory,
        filename=filename,
        data=PNG,
        mime_type="image/png",
        role=role,
        existing_ids=existing,
    )


class PlannerTests(unittest.TestCase):
    def test_prompts_ask_for_cinematic_structure_and_reference_locks(self):
        self.assertIn("景别", PROMPT_USER)
        self.assertIn("Reference lock", PROMPT_USER)
        self.assertIn("do not invent", SCRIPT_SYSTEM)
        self.assertIn("You do not render", SCRIPT_SYSTEM)
        rendered = fill(
            WORKFLOW_USER,
            idea="一个{杯子}",
            script="剧本",
            storyboard="分镜",
            prompts="提示词",
            references="None",
        )
        self.assertIn("一个{杯子}", rendered)
        self.assertIn('"title"', rendered)
        self.assertNotIn("{{", rendered)

    def test_chinese_idea_mentions_product_reference_without_inventing_extra_files(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            product = _ref(folder, "cup.png", "product", [])
            style = _ref(folder, "grade.png", "style", [product.id])
            workflow = build_local_workflow(
                "做一个 30 秒的陶瓷杯产品短片，桌子上的杯子要被看清楚",
                [product, style],
            )
        self.assertEqual(workflow.planner, "local")
        self.assertGreaterEqual(len(workflow.shots), 4)
        self.assertAlmostEqual(
            sum(shot.duration for shot in workflow.shots),
            workflow.total_duration,
            places=2,
        )
        hero = next(shot for shot in workflow.shots if shot.shot_type == "中近景")
        self.assertIn("cup.png", hero.image_prompt)
        self.assertIn("cup.png", hero.video_prompt)
        self.assertIn("不要重新设计", hero.reference_usage)
        self.assertIn("景别：", hero.image_prompt)
        self.assertIn("机位：", hero.image_prompt)
        self.assertIn("光线：", hero.image_prompt)
        for shot in workflow.shots:
            self.assertIn("grade.png", shot.image_prompt)
            self.assertIn("grade.png", shot.video_prompt)
            self.assertIn("只借用色调", shot.reference_usage)
            self.assertTrue(shot.camera)
            self.assertTrue(shot.lighting)
            self.assertTrue(shot.motion)
            self.assertIn("水印", shot.negative_prompt or "")
        self.assertIn("cup.png", workflow.generation_plan)
        self.assertIn("grade.png", workflow.generation_plan)
        self.assertIn("不是已经生成的视频", workflow.generation_plan)
        self.assertNotIn("跑鞋", workflow.raw_script or "")

    def test_duration_is_respected_and_clamped(self):
        for seconds in (6, 8, 12, 15, 22, 23, 30, 45, 90, 120):
            workflow = build_local_workflow(f"Make a {seconds} second film about a cup")
            self.assertAlmostEqual(workflow.total_duration, seconds, places=2)
            self.assertAlmostEqual(sum(shot.duration for shot in workflow.shots), seconds, places=2)
            self.assertTrue(all(shot.duration >= 1 for shot in workflow.shots))
        short = build_local_workflow("一条 3 秒的杯子广告")
        self.assertEqual(short.total_duration, 6)
        self.assertIn("3 秒", short.raw_script or "")
        minute = build_local_workflow("一条一分钟的杯子广告")
        self.assertEqual(minute.total_duration, 60)

    def test_english_idea_uses_english_prompts_and_no_fake_reference(self):
        workflow = build_local_workflow("Make a 20 second film about a ceramic cup on a table")
        self.assertEqual(workflow.total_duration, 20)
        self.assertEqual(len(workflow.shots), 5)
        blob = "\n".join(shot.image_prompt + shot.video_prompt for shot in workflow.shots)
        self.assertIn("Shot type:", blob)
        self.assertIn("Camera:", blob)
        self.assertIn("Lighting:", blob)
        self.assertIn("ceramic cup", blob.lower())
        self.assertNotIn("ref_", blob)
        self.assertIn("Do not invent a reference filename", blob)
        self.assertIn("not a rendered video", workflow.generation_plan)

    def test_different_ideas_do_not_share_a_hardcoded_story(self):
        cup = build_local_workflow("一条关于陶瓷杯的安静广告")
        shoe = build_local_workflow("一条关于跑鞋的运动广告")
        self.assertIn("陶瓷杯", cup.shots[1].image_prompt)
        self.assertIn("跑鞋", shoe.shots[1].image_prompt)
        self.assertNotIn("跑鞋", cup.shots[1].image_prompt)
        self.assertNotIn("陶瓷杯", shoe.shots[1].image_prompt)

    def test_character_reference_is_assigned_to_the_action_shot(self):
        with TemporaryDirectory() as directory:
            person = _ref(Path(directory), "face.png", "character", [])
            workflow = build_local_workflow("15 秒角色短片，一个人走进房间", [person])
        action = next(shot for shot in workflow.shots if "face.png" in shot.reference_usage and "动作由这个人完成" in shot.reference_usage)
        self.assertIn("face.png", action.image_prompt)
        self.assertIn("换成另一个人", action.negative_prompt or "")

    def test_reserved_request_includes_image_bytes_and_not_the_key(self):
        with TemporaryDirectory() as directory:
            product = _ref(Path(directory), "cup.png", "product", [])
            agent = VideoAgent(api_key="test-key")
            request = agent.build_grok_request("system", "look at the cup", [product])
        encoded = json.dumps(request)
        self.assertNotIn("test-key", encoded)
        content = request["messages"][1]["content"]
        images = [part for part in content if part["type"] == "image_url"]
        self.assertEqual(len(images), 1)
        self.assertTrue(images[0]["image_url"]["url"].startswith("data:image/png;base64,"))
        self.assertIn("cup.png", encoded)

    def test_local_planner_does_not_call_the_network(self):
        with patch("shotwright.engine.urllib.request.urlopen") as urlopen:
            workflow = VideoAgent(api_key="").create_workflow("一只杯子", [])
        urlopen.assert_not_called()
        self.assertEqual(workflow.planner, "local")
        self.assertFalse(workflow.used_fallback)

    def test_grok_hook_sends_references_and_failure_falls_back(self):
        with TemporaryDirectory() as directory:
            product = _ref(Path(directory), "cup.png", "product", [])
            seen = []

            def fake_urlopen(req, timeout=0):
                body = json.loads(req.data.decode())
                seen.append(body)
                self.assertIn("Bearer test-key", req.get_header("Authorization"))
                self.assertNotIn("test-key", req.data.decode())
                payload = {
                    "title": "杯",
                    "total_duration": 5,
                    "style_bible": "干净",
                    "generation_plan": "计划",
                    "shots": [
                        {
                            "id": 1,
                            "duration": 5,
                            "description": "杯子",
                            "image_prompt": "一只杯子",
                            "video_prompt": "杯子转动",
                        }
                    ],
                }
                raw = json.dumps(
                    {"choices": [{"message": {"content": json.dumps(payload, ensure_ascii=False)}}]}
                ).encode()

                class Response:
                    def __enter__(self):
                        return self

                    def __exit__(self, *args):
                        return False

                    def read(self):
                        return raw

                return Response()

            with patch("shotwright.engine.urllib.request.urlopen", fake_urlopen):
                workflow = VideoAgent(api_key="test-key").create_workflow("一只杯子", [product])
        self.assertEqual(workflow.planner, "grok")
        self.assertEqual(len(seen), 4)
        self.assertTrue(any("cup.png" in json.dumps(body) for body in seen))
        self.assertTrue(any(part.get("type") == "image_url" for part in seen[0]["messages"][1]["content"]))
        self.assertIn("cup.png", workflow.shots[0].image_prompt)
        self.assertIn("没有调用视频生成", workflow.planner_note)

        with patch("shotwright.engine.urllib.request.urlopen", side_effect=urllib.error.URLError("offline")):
            fallback = VideoAgent(api_key="test-key").create_workflow("一只杯子", [product])
        self.assertTrue(fallback.used_fallback)
        self.assertEqual(fallback.planner, "local")
        self.assertIn("cup.png", fallback.generation_plan)
        self.assertNotIn("test-key", fallback.planner_note)


if __name__ == "__main__":
    unittest.main()
