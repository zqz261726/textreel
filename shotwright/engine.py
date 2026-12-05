"""Agent 核心。

默认用本地规划器，根据想法和参考图写出剧本、分镜和提示词。
配置了 GROK_API_KEY 时，才会把同一套提示词和参考图发给 Grok 的对话接口。
那个接口只负责规划。这里没有视频生成调用。
"""

from __future__ import annotations

import base64
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

from shotwright.keys import planning_api_key

from shotwright.models import ReferenceImage, Shot, Workflow
from shotwright.prompts import (
    PROMPT_SYSTEM,
    PROMPT_USER,
    SCRIPT_SYSTEM,
    SCRIPT_USER,
    STORYBOARD_SYSTEM,
    STORYBOARD_USER,
    WORKFLOW_SYSTEM,
    WORKFLOW_USER,
)

_DURATION_SEC = re.compile(
    r"(\d{1,3})\s*(?:秒钟|秒)|(\d{1,3})\s*(?:seconds|second|secs|sec|s)\b",
    re.I,
)
_DURATION_MIN = re.compile(
    r"(\d{1,2})\s*(?:分钟)|(\d{1,2})\s*(?:minutes|minute|mins|min)\b",
    re.I,
)
_CHARACTER_HINT = re.compile(
    r"人物|角色|人设|主角|模特|肖像|character|protagonist|portrait",
    re.I,
)
_SHOW_PERSON = re.compile(
    r"人物|角色|用户|一个人|人们|手|生活|日常|家|lifestyle|person|people|user|hands|home",
    re.I,
)

_ROLE_NAME = {
    "zh": {
        "product": "产品外观",
        "character": "角色",
        "style": "风格",
        "scene": "场景",
        "other": "其他参考",
    },
    "en": {
        "product": "product appearance",
        "character": "character",
        "style": "style",
        "scene": "scene",
        "other": "supporting reference",
    },
}

# 景别、机位、光线、运动、构图。描述里的 {brief} 会换成用户的想法。
_BEATS: dict[str, dict[str, dict[str, str]]] = {
    "establish": {
        "zh": {
            "shot_type": "全景",
            "camera": "眼平，24mm，缓慢横移，中间不切换",
            "lighting": "使用场景里真实的主光，主光在画面左侧，曝光留住亮部层次",
            "motion": "只有环境在轻微运动，主体先不占满画面",
            "composition": "前景、即将放置主体的位置、背景分成三层，地平线保持水平",
            "description": "先用环境和光线交代「{brief}」发生的地方，主体稍后再进入。",
        },
        "en": {
            "shot_type": "wide",
            "camera": "eye level, 24mm, slow lateral move, no cut",
            "lighting": "practical light already in the space, key from frame-left, highlights kept",
            "motion": "only the room moves a little; the subject does not fill the frame yet",
            "composition": "foreground, a place reserved for the subject, and background in three layers",
            "description": "Open on the place where “{brief}” happens. Light and space first, subject second.",
        },
    },
    "hero": {
        "zh": {
            "shot_type": "中近景",
            "camera": "略低于眼平，35mm，一次缓慢推近",
            "lighting": "主光仍从画面左侧来，一条细轮廓光把主体和背景分开",
            "motion": "主体完成一个能看懂的小动作，例如亮起、转过或被放正",
            "composition": "主体放在三分线上，背景能认出上一镜的空间，但不再抢注意力",
            "description": "第一次把主体看清楚，让观众明白这条片子在讲：{brief}",
        },
        "en": {
            "shot_type": "medium close-up",
            "camera": "slightly below eye level, 35mm, one slow push-in",
            "lighting": "key light still from frame-left, a thin rim separating subject and background",
            "motion": "the subject does one readable action: it lights, turns, or is set straight",
            "composition": "subject on a third, background still recognizable from the opening shot",
            "description": "The subject becomes readable for the first time. The film is about: {brief}",
        },
    },
    "detail": {
        "zh": {
            "shot_type": "特写",
            "camera": "接近微距，机位基本固定，只有很短的滑轨",
            "lighting": "柔光从画面左侧扫过材质，高光跟着表面走，不要打成一片白",
            "motion": "只动一个局部：指示、蒸汽、纹理或一次接触",
            "composition": "材质占满大部分画幅，边缘留一点环境，证明没有换地方",
            "description": "贴近关键细节，把「{brief}」里真正要被看见的质感或功能讲清楚。",
        },
        "en": {
            "shot_type": "close-up",
            "camera": "near-macro, almost locked, a very short slide",
            "lighting": "soft frame-left light across the material, highlights follow the surface",
            "motion": "one local action only: a signal, steam, texture, or a single touch",
            "composition": "material fills most of the frame, with a rim of the same room at the edge",
            "description": "Move close to the detail that makes “{brief}” specific.",
        },
    },
    "use_human": {
        "zh": {
            "shot_type": "中景",
            "camera": "侧面，40mm，轻轻跟随动作，不环绕",
            "lighting": "主光方向不变，人脸如果入画，亮度不要高于主体",
            "motion": "同一个人完成一个完整的小动作，手和主体的关系要看得懂",
            "composition": "人和主体同时在画里，动作从左往右，结束时主体仍然完整",
            "description": "一个人以自然的速度使用或面对主体，对应：{brief}。不给可辨认的陌生人正脸。",
        },
        "en": {
            "shot_type": "medium",
            "camera": "from the side, 40mm, a light follow, no orbit",
            "lighting": "same key direction; if a face enters, it stays dimmer than the subject",
            "motion": "one person completes a small action; the hand-to-subject relationship stays clear",
            "composition": "person and subject share the frame, action moves left to right, subject stays whole",
            "description": "A person uses or faces the subject at a natural pace, for: {brief}. No identifiable stranger's face.",
        },
    },
    "use_locked": {
        "zh": {
            "shot_type": "中景",
            "camera": "侧面，40mm，轻轻跟随，不环绕",
            "lighting": "主光仍在画面左侧，脸部亮度服从人物参考图的明暗",
            "motion": "参考图里的那个人完成一个完整小动作，服装和发型保持不变",
            "composition": "人物和主体同框，动作路径清楚，结束时两者都完整",
            "description": "由参考图中的人物来完成动作，让「{brief}」被看懂。不要换成另一个人。",
        },
        "en": {
            "shot_type": "medium",
            "camera": "from the side, 40mm, a light follow, no orbit",
            "lighting": "key stays frame-left; the face follows the brightness of the character reference",
            "motion": "the person from the character reference completes one small action; hair and clothes stay",
            "composition": "person and subject share the frame, the action reads, both stay intact at the end",
            "description": "The person in the character reference performs the action for “{brief}”. Do not recast them.",
        },
    },
    "use_object": {
        "zh": {
            "shot_type": "中景",
            "camera": "眼平，40mm，固定或一次轻微推近",
            "lighting": "主光仍从画面左侧来，不因为动作改变色温",
            "motion": "主体自己完成一个能看懂的动作，不安排人物正脸",
            "composition": "主体居中偏三分线，四周留出它运动的空间",
            "description": "让主体自己把「{brief}」表演出来，不加入没有交代过的人物。",
        },
        "en": {
            "shot_type": "medium",
            "camera": "eye level, 40mm, locked or one gentle push",
            "lighting": "key stays frame-left; the action does not change the color temperature",
            "motion": "the subject performs one readable action by itself; no face enters",
            "composition": "subject near a third, with room around it for the motion",
            "description": "Let the subject itself demonstrate “{brief}”. Do not add an unplanned person.",
        },
    },
    "mood": {
        "zh": {
            "shot_type": "中全景",
            "camera": "固定机位，50mm，非常慢的变焦",
            "lighting": "维持左侧主光，阴影比前面的镜头略深，但不换色",
            "motion": "动作几乎停住，只保留环境里的轻微运动",
            "composition": "留出安静的空位，主体变小，但仍然能被认出来",
            "description": "把节奏放慢，让「{brief}」的情绪停一会儿，画风不换。",
        },
        "en": {
            "shot_type": "medium-wide",
            "camera": "locked frame, 50mm, a very slow zoom",
            "lighting": "frame-left key remains; shadows a little deeper, color unchanged",
            "motion": "action almost settles; only a small movement in the room remains",
            "composition": "quiet space around a smaller but still recognizable subject",
            "description": "Slow down and hold the feeling of “{brief}” without changing the look.",
        },
    },
    "close": {
        "zh": {
            "shot_type": "近景",
            "camera": "眼平，50mm，机位固定",
            "lighting": "均匀的左侧主光，背景干净，不要突然变暗或变色",
            "motion": "运动慢到几乎静止，适合作为结束",
            "composition": "主体完整、居中，四周留出标题安全区，但不要在画面里生成文字",
            "description": "收到一个干净的结束画面，把「{brief}」停在这里。不要渲染标题或字幕。",
        },
        "en": {
            "shot_type": "close",
            "camera": "eye level, 50mm, locked off",
            "lighting": "even frame-left key, clean background, no sudden dim or color shift",
            "motion": "motion slows until the frame can end",
            "composition": "subject whole and centered, with title-safe space, and no rendered words",
            "description": "Land on a clean final frame for “{brief}”. Do not render a title or subtitle.",
        },
    },
}

_BEAT_WEIGHTS = {
    4: [("establish", 0.22), ("hero", 0.34), ("use", 0.28), ("close", 0.16)],
    5: [
        ("establish", 0.16),
        ("hero", 0.24),
        ("detail", 0.18),
        ("use", 0.26),
        ("close", 0.16),
    ],
    6: [
        ("establish", 0.14),
        ("hero", 0.20),
        ("detail", 0.16),
        ("use", 0.20),
        ("mood", 0.14),
        ("close", 0.16),
    ],
}


def fill(template: str, **kwargs: str) -> str:
    """替换提示词占位符。传入的正文按原样保留，花括号不会被再解析。"""
    return template.format(**{key: str(value) for key, value in kwargs.items()})


def detect_language(text: str) -> str:
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    if cjk == 0 and latin == 0:
        return "zh"
    return "zh" if cjk >= latin else "en"


def _matched_number(match: re.Match[str] | None) -> int | None:
    if match is None:
        return None
    for group in match.groups():
        if group:
            return int(group)
    return None


def parse_duration(idea: str) -> tuple[int, int | None]:
    """返回 (采用的秒数, 用户写的秒数或 None)。采用值限制在 6 到 120 秒。"""
    requested = _matched_number(_DURATION_SEC.search(idea))
    if requested is None:
        minutes = _matched_number(_DURATION_MIN.search(idea))
        if minutes is not None:
            requested = minutes * 60
    if requested is None and re.search(r"一分钟|(?:a|one)\s+minute\b", idea, re.I):
        requested = 60
    if requested is None:
        return 30, None
    return max(6, min(requested, 120)), requested


def title_from_idea(idea: str, lang: str) -> str:
    line = re.split(r"[。！？!?\n]", idea.strip())[0]
    line = re.sub(
        r"^(请)?(帮我)?(做一个|做一支|做一条|制作一个|制作一支|生成一个|create a|make a|produce a)\s*",
        "",
        line,
        flags=re.I,
    )
    line = re.sub(
        r"^(\d{1,3}\s*(?:秒钟|秒|minutes|minute|mins|min|seconds|second|secs|sec|s)\s*(?:的)?)",
        "",
        line,
        flags=re.I,
    )
    line = line.strip(" ：:，,")
    if not line:
        return "未命名短片" if lang == "zh" else "Untitled short"
    limit = 28 if lang == "zh" else 48
    if len(line) > limit:
        return line[:limit].rstrip() + ("…" if lang == "zh" else "...")
    return line


def brief_from_idea(idea: str) -> str:
    text = " ".join(idea.strip().split())
    if len(text) > 90:
        return text[:90].rstrip() + "…"
    return text


def sanitize_filename(name: str) -> str:
    base = Path(name).name
    base = re.sub(r"[^A-Za-z0-9._-]", "_", base).strip("._") or "image"
    return base[:80]


def guess_mime(mime_type: str, filename: str) -> str:
    known = {"image/png", "image/jpeg", "image/webp"}
    if mime_type == "image/jpg":
        return "image/jpeg"
    if mime_type in known:
        return mime_type
    return {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
    }.get(Path(filename).suffix.lower(), "image/png")


def save_reference_file(
    directory: Path | str,
    *,
    filename: str,
    data: bytes,
    mime_type: str,
    role: str,
    existing_ids: list[str],
) -> ReferenceImage:
    """把上传的参考图写进会话目录，并分配稳定的 ref_N 编号。"""
    folder = Path(directory)
    folder.mkdir(parents=True, exist_ok=True)
    numbers = []
    for ref_id in existing_ids:
        match = re.fullmatch(r"ref_(\d+)", ref_id)
        if match:
            numbers.append(int(match.group(1)))
    ref_id = f"ref_{max(numbers, default=0) + 1}"
    path = folder / f"{ref_id}_{sanitize_filename(filename)}"
    path.write_bytes(data)
    return ReferenceImage(
        id=ref_id,
        filename=Path(filename).name or ref_id,
        mime_type=guess_mime(mime_type, filename),
        role=role or "auto",
        path=str(path),
    )


def format_reference_block(references: list[ReferenceImage]) -> str:
    if not references:
        return "None. Do not invent reference images, ids, or filenames."
    lines = []
    for ref in references:
        readable = "yes" if ref.path and Path(ref.path).is_file() else "no"
        lines.append(
            f"- {ref.id}: filename={ref.filename}; declared_role={ref.role or 'auto'}; "
            f"mime={ref.mime_type}; local_file={readable}"
        )
    return "\n".join(lines)


def reference_data_url(ref: ReferenceImage) -> str | None:
    if not ref.path:
        return None
    path = Path(ref.path)
    if not path.is_file():
        return None
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{ref.mime_type or 'image/png'};base64,{encoded}"


def _effective_role(ref: ReferenceImage, index: int, idea: str) -> str:
    if ref.role and ref.role != "auto":
        return ref.role
    if index == 0:
        return "character" if _CHARACTER_HINT.search(idea) else "product"
    if index == 1:
        return "style"
    if index == 2:
        return "scene"
    return "other"


def _annotate(references: list[ReferenceImage], idea: str) -> list[tuple[ReferenceImage, str, str]]:
    return [
        (ref, _effective_role(ref, index, idea), ref.role or "auto")
        for index, ref in enumerate(references)
    ]


def _fmt_seconds(value: float) -> str:
    if abs(value - round(value)) < 1e-6:
        return str(int(round(value)))
    return f"{value:.1f}"


def _allocate(total: int, weights: list[tuple[str, float]]) -> list[tuple[str, float]]:
    remaining = float(total) - len(weights)
    if remaining < 0:
        share = round(total / len(weights), 1)
        durations = [share] * len(weights)
    else:
        durations = [round(1 + remaining * weight, 1) for _, weight in weights]
    drift = round(total - sum(durations), 1)
    durations[-1] = round(durations[-1] + drift, 1)
    # 避免四舍五入把最后一镜压成 0 或负数。
    if durations[-1] < 1:
        need = round(1 - durations[-1], 1)
        durations[-1] = 1.0
        for index in range(len(durations) - 2, -1, -1):
            spare = round(durations[index] - 1, 1)
            if spare <= 0:
                continue
            take = min(spare, need)
            durations[index] = round(durations[index] - take, 1)
            need = round(need - take, 1)
            if need <= 0:
                break
    return [(name, duration) for (name, _), duration in zip(weights, durations)]


def _shot_count(duration: int) -> int:
    if duration <= 12:
        return 4
    if duration <= 22:
        return 5
    return 6


def _style_bible(idea: str, lang: str, has_style_ref: bool) -> str:
    if re.search(r"智能家居|家居", idea):
        look = {
            "zh": "温暖的居家科技感：木色和自然肤色打底，金属和屏幕只做小面积冷色，光要像真实住宅，不像展厅。",
            "en": "Warm tech-at-home look: wood and natural skin underneath, metal and screens as small cool accents, light like a real apartment rather than a showroom.",
        }[lang]
    elif re.search(r"科技|智能|未来|tech|futur|sci-fi|cyber", idea, re.I):
        look = {
            "zh": "克制的科技商业片：几何干净，饱和度不高，高光沿着材质走，不要堆霓虹。",
            "en": "Restrained tech commercial: clean geometry, modest saturation, highlights that follow the material, no neon clutter.",
        }[lang]
    elif re.search(r"温暖|温馨|美食|cozy|warm|food", idea, re.I):
        look = {
            "zh": "温暖的生活商业片：实用光、软阴影、自然色，像室内的下午，而不是影棚硬光。",
            "en": "Warm lifestyle commercial: practical light, soft shadows, natural color, like a real indoor afternoon rather than hard studio light.",
        }[lang]
    elif re.search(r"奢|高级|premium|luxury|elegant", idea, re.I):
        look = {
            "zh": "安静的高级感：留白或深色，单一主光，材质真实，动作慢。",
            "en": "Quiet premium look: open space or deep tones, one key light, real materials, slow movement.",
        }[lang]
    else:
        look = {
            "zh": "清楚的商业短片：有电影感，但不过度调色；主体永远比背景重要。",
            "en": "Clear commercial short: cinematic without a heavy grade; the subject stays more important than the background.",
        }[lang]
    if has_style_ref:
        lock = {
            "zh": "色彩、对比和质感以风格参考图为准，不要另起一套调色，也不要换成动画或插画。",
            "en": "Color, contrast, and texture follow the style reference. Do not invent a second grade or switch to animation or illustration.",
        }[lang]
    else:
        lock = {
            "zh": "没有风格参考图。全片只遵守这一条，不要中途换成另一种媒介。",
            "en": "No style reference was uploaded. Keep this one look, and do not switch medium midway.",
        }[lang]
    light = {
        "zh": "全片主光来自画面左侧，不要换边。",
        "en": "Key light stays from frame-left in every shot.",
    }[lang]
    return f"{look}{lock}{light}" if lang == "zh" else f"{look} {lock} {light}"


def _tag(ref: ReferenceImage, lang: str) -> str:
    if lang == "zh":
        return f"{ref.id}（{ref.filename}）"
    return f"{ref.id} ({ref.filename})"


def _usage_sentence(
    beat: str,
    ref: ReferenceImage,
    role: str,
    declared: str,
    lang: str,
) -> str:
    tag = _tag(ref, lang)
    role_name = _ROLE_NAME[lang].get(role, role)
    if lang == "zh":
        prefix = f"{tag}上传时未指定用途，本镜按{role_name}使用。" if declared == "auto" else f"{tag}"
        product = {
            "establish": "产品先不要占满画面，但颜色和外形不能和这张产品图矛盾。",
            "hero": "这是产品外观锁定：外形、比例、颜色、材质和标志都与该图一致，不要重新设计。",
            "detail": "材质和结构必须来自这张产品图，不要发明新的零件或标志。",
            "use": "产品在动作里保持与该图相同的外形，不能因为运动而变形。",
            "mood": "产品可以退远，但轮廓仍要对得上这张图。",
            "close": "结束画面里的产品仍然是这张图，不要换成另一个型号。",
        }
        character = {
            "establish": "人物可以尚未入画；一旦出现，必须是这张图里的同一个人。",
            "hero": "锁定五官、发型和服装，不要换成别人。",
            "detail": "如果出现手或身体局部，也要符合这个人的服装和年龄。",
            "use": "动作由这个人完成，五官、发型和服装保持不变。",
            "mood": "仍然是同一个人，不要更换面孔。",
            "close": "如果人物还在画里，身份与这张图一致。",
        }
        if role == "product":
            body = product.get(beat, product["hero"])
        elif role == "character":
            body = character.get(beat, character["use"])
        elif role == "style":
            body = "只借用色调、对比和质感，不要把这张风格图里的物体复制进画面。"
        elif role == "scene":
            body = "空间布局和主要材质跟这张场景图一致，机位可以改变。"
        else:
            body = "作为辅助参考，不要改掉图里已经明确的形状和颜色。"
        joiner = "" if prefix.endswith("。") else "："
        return f"{prefix}{joiner}{body}"

    prefix = (
        f"{tag} was uploaded without a role; this shot treats it as {role_name}."
        if declared == "auto"
        else f"{tag}."
    )
    product = {
        "establish": "Do not fill the frame with the product yet, but color and form must not contradict this image.",
        "hero": "This is the product lock: shape, proportion, color, material, and marks match the image. Do not redesign.",
        "detail": "Materials and parts must come from this product image. Do not invent hardware or marks.",
        "use": "The product keeps this shape through the action. Motion must not warp it.",
        "mood": "The product may sit farther away, but its silhouette still matches this image.",
        "close": "The product in the final frame is still this one. Do not swap the model.",
    }
    character = {
        "establish": "The person may be absent at the start; once visible, it is the same person as this image.",
        "hero": "Lock face, hair, and wardrobe. Do not recast.",
        "detail": "Hands or partial body still belong to this person's clothes and age.",
        "use": "This person performs the action. Face, hair, and wardrobe stay unchanged.",
        "mood": "Same person, no face swap.",
        "close": "If the person remains, identity matches this image.",
    }
    if role == "product":
        body = product.get(beat, product["hero"])
    elif role == "character":
        body = character.get(beat, character["use"])
    elif role == "style":
        body = "Borrow only the grade, contrast, and texture. Do not copy objects out of this style frame."
    elif role == "scene":
        body = "Match this scene's layout and materials. The camera angle may change."
    else:
        body = "Use it as support. Do not change shapes and colors that the image already makes clear."
    return f"{prefix} {body}"


def _usage_text(
    beat: str,
    chosen: list[tuple[ReferenceImage, str, str]],
    lang: str,
) -> str:
    if not chosen:
        if lang == "zh":
            return "本镜头不使用参考图，不要编造参考文件名。"
        return "This shot uses no reference image. Do not invent a reference filename."
    sentences = [_usage_sentence(beat, ref, role, declared, lang) for ref, role, declared in chosen]
    return "".join(sentences) if lang == "zh" else " ".join(sentences)


def _choose_references(
    beat: str,
    annotated: list[tuple[ReferenceImage, str, str]],
    show_person: bool,
) -> list[tuple[ReferenceImage, str, str]]:
    grouped: dict[str, list[tuple[ReferenceImage, str, str]]] = {}
    for item in annotated:
        grouped.setdefault(item[1], []).append(item)

    chosen: list[tuple[ReferenceImage, str, str]] = []
    seen: set[str] = set()

    def add(role: str, limit: int | None = None) -> None:
        count = 0
        for item in grouped.get(role, []):
            if item[0].id in seen:
                continue
            chosen.append(item)
            seen.add(item[0].id)
            count += 1
            if limit is not None and count >= limit:
                return

    if beat == "establish":
        add("scene")
        add("style")
        if "scene" not in {role for _, role, _ in chosen}:
            add("product", 1)
            if show_person:
                add("character", 1)
    elif beat == "hero":
        add("product", 1)
        if show_person:
            add("character", 1)
        add("style")
    elif beat == "detail":
        add("product", 1)
        if not grouped.get("product") and show_person:
            add("character", 1)
        add("style")
    elif beat == "use":
        if show_person:
            add("character", 1)
        add("product", 1)
        add("scene", 1)
        add("style")
    elif beat == "mood":
        add("style")
        add("scene", 1)
        if show_person:
            add("character", 1)
    elif beat == "close":
        add("product", 1)
        add("style")
        if show_person:
            add("character", 1)

    if not chosen and annotated:
        chosen.append(annotated[0])
    return chosen


def _logical_beat(beat: str) -> str:
    if beat.startswith("use"):
        return "use"
    return beat


def _negative(lang: str, roles: set[str], anonymous_person: bool) -> str:
    if lang == "zh":
        parts = [
            "模糊",
            "低清晰度",
            "水印",
            "字幕",
            "随机文字",
            "乱码",
            "多余手指",
            "肢体畸形",
            "闪烁",
            "身份在镜头间漂移",
            "突然更换画风",
            "主光换边",
        ]
        if "product" in roles:
            parts.extend(["产品被重新设计", "比例错误", "颜色偏离参考图", "多余标志", "产品几何扭曲"])
        if "character" in roles:
            parts.extend(["换成另一个人", "五官漂移", "服装与参考图不一致"])
        elif anonymous_person:
            parts.append("可辨认的陌生人正脸")
        if "style" in roles:
            parts.extend(["与风格参考冲突的调色", "突然变成另一种媒介"])
        if "scene" in roles:
            parts.append("空间结构与场景参考明显矛盾")
        return "，".join(parts)

    parts = [
        "blur",
        "low detail",
        "watermark",
        "subtitles",
        "random text",
        "garbled letters",
        "extra fingers",
        "distorted anatomy",
        "flicker",
        "identity drift between shots",
        "sudden style change",
        "key light switching sides",
    ]
    if "product" in roles:
        parts.extend(["redesigned product", "wrong proportions", "color drift from the reference", "extra logo", "warped product"])
    if "character" in roles:
        parts.extend(["different person", "face drift", "wardrobe change"])
    elif anonymous_person:
        parts.append("identifiable stranger face")
    if "style" in roles:
        parts.extend(["grade that conflicts with the style reference", "sudden medium change"])
    if "scene" in roles:
        parts.append("space that contradicts the scene reference")
    return ", ".join(parts)


def _image_prompt(
    lang: str,
    brief: str,
    fields: dict[str, str],
    style: str,
    usage: str,
) -> str:
    if lang == "zh":
        return (
            f"主体：{brief}。"
            f"景别：{fields['shot_type']}。"
            f"构图：{fields['composition']}。"
            f"机位：{fields['camera']}。"
            f"光线：{fields['lighting']}。"
            f"风格：{style}"
            f"参考锁定：{usage}"
            "约束：不要字幕、水印和乱码文字；不要在镜头之间更换身份、产品外形或画风。"
        )
    return (
        f"Subject: {brief}. "
        f"Shot type: {fields['shot_type']}. "
        f"Composition: {fields['composition']}. "
        f"Camera: {fields['camera']}. "
        f"Lighting: {fields['lighting']}. "
        f"Style: {style} "
        f"Reference lock: {usage} "
        "Constraints: no subtitles, watermark, or garbled text; do not change identity, product geometry, or style between shots."
    )


def _video_prompt(
    lang: str,
    brief: str,
    duration: float,
    fields: dict[str, str],
    usage: str,
    index: int,
) -> str:
    seconds = _fmt_seconds(duration)
    if lang == "zh":
        continuity = (
            "这是开场，没有上一镜。"
            if index == 0
            else "承接上一镜：主光仍从画面左侧来，服装、产品外形和画风不要跳。"
        )
        return (
            f"起始画面：{fields['shot_type']}，{brief}。"
            f"主体运动：{fields['motion']}。"
            f"运镜：{fields['camera']}。"
            f"时长：{seconds} 秒。"
            f"衔接：{continuity}"
            f"参考锁定：{usage}"
            "时间约束：不要闪烁，不要身份渐变，不要把产品扭变形，不要突然更换风格。"
        )
    continuity = (
        "This is the opening shot; there is no previous shot."
        if index == 0
        else "Continue the previous shot: key light stays frame-left, and wardrobe, product geometry, and style do not jump."
    )
    return (
        f"Opening frame: {fields['shot_type']}, {brief}. "
        f"Subject motion: {fields['motion']}. "
        f"Camera move: {fields['camera']}. "
        f"Duration: {seconds} seconds. "
        f"Continuity: {continuity} "
        f"Reference lock: {usage} "
        "Temporal constraints: no flicker, no identity morph, no warped product, no sudden style change."
    )


def _cover_missing_references(
    shots: list[Shot],
    annotated: list[tuple[ReferenceImage, str, str]],
    lang: str,
) -> None:
    used = {ref_id for shot in shots for ref_id in shot.reference_ids}
    missing = [item for item in annotated if item[0].id not in used]
    if not missing or not shots:
        return
    target = shots[1] if len(shots) > 1 else shots[0]
    extra = _usage_text("hero", missing, lang)
    target.reference_usage = f"{target.reference_usage}{extra}" if lang == "zh" else f"{target.reference_usage} {extra}"
    target.image_prompt = f"{target.image_prompt} {extra}"
    target.video_prompt = f"{target.video_prompt} {extra}"
    target.reference_ids.extend(item[0].id for item in missing)


def _render_script(
    lang: str,
    title: str,
    duration: int,
    requested: int | None,
    brief: str,
    style: str,
    annotated: list[tuple[ReferenceImage, str, str]],
    shots: list[Shot],
) -> str:
    if requested is not None and requested != duration:
        duration_line = (
            f"按 {duration} 秒规划。想法里写的是 {requested} 秒，这里限制在 6 到 120 秒。"
            if lang == "zh"
            else f"Planned at {duration} seconds. The idea said {requested}, which is outside 6–120."
        )
    else:
        duration_line = f"{duration} 秒。" if lang == "zh" else f"{duration} seconds."

    picked = [shots[0]]
    if len(shots) > 2:
        picked.append(shots[len(shots) // 2])
    if shots[-1] is not picked[-1]:
        picked.append(shots[-1])

    if lang == "zh":
        outline = f"这条片子围绕「{brief}」展开。" + "".join(shot.description for shot in picked)
        if annotated:
            lines = []
            for ref, role, declared in annotated:
                how = "未指定，规划时按" + _ROLE_NAME["zh"][role] if declared == "auto" else _ROLE_NAME["zh"].get(role, role)
                users = "、".join(str(shot.id) for shot in shots if ref.id in shot.reference_ids) or "暂未分到具体镜头"
                lines.append(f"- {ref.id} {ref.filename}：用途是{how}。用在镜头 {users}。")
            consistency = "\n".join(lines)
        else:
            consistency = "没有上传参考图。不要编造参考文件名。全片只靠下面的风格保持一致。"
        return (
            f"## 标题\n{title}\n\n"
            f"## 时长\n{duration_line}\n\n"
            f"## 大纲\n{outline}\n\n"
            f"## 卖点与情绪\n观众要记住的只有一件事：{brief}。情绪靠可见的动作，不靠空泛的形容词。\n\n"
            f"## 受众\n不看旁白也能看懂「{brief}」的人。\n\n"
            f"## 视觉一致性\n{consistency}\n\n"
            f"## 风格\n{style}\n\n"
            "## 约束\n不要字幕、水印和随机文字。人物身份和产品外形全程不变。主光不要换到画面右侧。\n"
        )

    outline = f"The film is about “{brief}”. " + " ".join(shot.description for shot in picked)
    if annotated:
        lines = []
        for ref, role, declared in annotated:
            how = f"unspecified, treated as {role}" if declared == "auto" else role
            users = ", ".join(str(shot.id) for shot in shots if ref.id in shot.reference_ids) or "not tied to one shot yet"
            lines.append(f"- {ref.id} {ref.filename}: role is {how}. Used in shot {users}.")
        consistency = "\n".join(lines)
    else:
        consistency = "No reference image was uploaded. Do not invent filenames. Consistency comes only from the style below."
    return (
        f"## Title\n{title}\n\n"
        f"## Duration\n{duration_line}\n\n"
        f"## Outline\n{outline}\n\n"
        f"## Point and tone\nThe viewer should remember one thing: {brief}. Feeling comes from a visible action.\n\n"
        f"## Audience\nSomeone who can understand “{brief}” without a voiceover.\n\n"
        f"## Consistency\n{consistency}\n\n"
        f"## Style\n{style}\n\n"
        "## Constraints\nNo subtitles, watermarks, or random text. Identity and product geometry stay fixed. Key light does not move to frame-right.\n"
    )


def _render_storyboard(lang: str, shots: list[Shot]) -> str:
    blocks = []
    for shot in shots:
        seconds = _fmt_seconds(shot.duration)
        if lang == "zh":
            blocks.append(
                f"### 镜头 {shot.id}\n"
                f"- 时长：{seconds} 秒\n"
                f"- 景别：{shot.shot_type}\n"
                f"- 画面：{shot.description}\n"
                f"- 机位与运镜：{shot.camera}\n"
                f"- 光线：{shot.lighting}\n"
                f"- 主体运动：{shot.motion}\n"
                f"- 参考图：{shot.reference_usage}\n"
            )
        else:
            blocks.append(
                f"### Shot {shot.id}\n"
                f"- Duration: {seconds} seconds\n"
                f"- Shot type: {shot.shot_type}\n"
                f"- Action: {shot.description}\n"
                f"- Camera: {shot.camera}\n"
                f"- Lighting: {shot.lighting}\n"
                f"- Subject motion: {shot.motion}\n"
                f"- References: {shot.reference_usage}\n"
            )
    return "\n".join(blocks)


def _render_prompts(lang: str, shots: list[Shot]) -> str:
    blocks = []
    for shot in shots:
        if lang == "zh":
            blocks.append(
                f"### 镜头 {shot.id}\n\n"
                f"图像提示词：{shot.image_prompt}\n\n"
                f"视频提示词：{shot.video_prompt}\n\n"
                f"负面与约束：{shot.negative_prompt}\n"
            )
        else:
            blocks.append(
                f"### Shot {shot.id}\n\n"
                f"Image prompt: {shot.image_prompt}\n\n"
                f"Video prompt: {shot.video_prompt}\n\n"
                f"Negative: {shot.negative_prompt}\n"
            )
    return "\n".join(blocks)


def _render_plan(
    lang: str,
    style: str,
    shots: list[Shot],
    references: list[ReferenceImage],
    sent: bool,
) -> str:
    if lang == "zh":
        lines = [
            "这是拍摄与提示词计划，不是已经生成的视频。",
            "这里不写帧率、种子、步数或某个视频接口的参数；那些要等真正接上生成模型后再定。",
            f"全片风格：{style}",
            "",
            "参考图清单：",
        ]
        if references:
            for ref in references:
                lines.append(f"- {ref.id} {ref.filename}（上传角色：{ref.role or 'auto'}）")
        else:
            lines.append("- 无。不要编造参考文件名。")
        lines.append("")
        lines.append("如果以后把某个镜头交给图像或视频模型，连同下面这些文件一起提交。本原型不会代发。")
        for shot in shots:
            names = [ref.filename for ref in references if ref.id in shot.reference_ids]
            attached = "、".join(names) if names else "不附参考图"
            lines.append(
                f"- 镜头 {shot.id}（{_fmt_seconds(shot.duration)} 秒，{shot.shot_type}）：{attached}。"
                f"{shot.reference_usage}"
            )
        if sent:
            lines.append("")
            lines.append("Grok 规划请求已经发送，参考图包含在对话内容里。没有调用视频生成接口。")
        else:
            lines.append("")
            lines.append(
                "预留的 Grok 规划请求会在剧本、分镜、提示词、工作流四步中附上这些图片文件。"
                "当前没有配置 XAI_API_KEY 或 GROK_API_KEY，所以规划请求没有发送。"
            )
        return "\n".join(lines)

    lines = [
        "This is a shooting and prompt plan, not a rendered video.",
        "It does not set frame rate, seed, steps, or a video-API payload. Those belong to a generator that is not connected.",
        f"Style: {style}",
        "",
        "Reference images:",
    ]
    if references:
        for ref in references:
            lines.append(f"- {ref.id} {ref.filename} (uploaded role: {ref.role or 'auto'})")
    else:
        lines.append("- None. Do not invent a reference filename.")
    lines.append("")
    lines.append("If a later image or video model receives a shot, attach the files named below. This prototype does not send them.")
    for shot in shots:
        names = [ref.filename for ref in references if ref.id in shot.reference_ids]
        attached = ", ".join(names) if names else "no reference file"
        lines.append(
            f"- Shot {shot.id} ({_fmt_seconds(shot.duration)}s, {shot.shot_type}): {attached}. {shot.reference_usage}"
        )
    if sent:
        lines.append("")
        lines.append("The Grok planning request was sent, with the reference images in the message. No video API was called.")
    else:
        lines.append("")
        lines.append(
            "The reserved Grok planning request would attach these files on the script, storyboard, prompt, and workflow steps. "
            "XAI_API_KEY and GROK_API_KEY are not set, so the planning request was not sent."
        )
    return "\n".join(lines)


def _local_planner_note(lang: str) -> str:
    if lang == "zh":
        return (
            "这次用本地规划器完成编排。没有配置 XAI_API_KEY 或 GROK_API_KEY，所以规划请求没有发送。"
            "参考图已经写进镜头提示词和生成计划。"
            "这一步只写计划。生成图像或视频需要密钥，并且要明确选择生成。"
        )
    return (
        "The local planner built this workflow. XAI_API_KEY and GROK_API_KEY are not set, "
        "so the planning request was not sent. "
        "Reference images are written into the shot prompts and the generation plan. "
        "This step is only a plan. Image or video generation needs a key and an explicit request."
    )


def build_local_workflow(
    idea: str,
    references: list[ReferenceImage] | None = None,
    *,
    duration_override: int | None = None,
    language: str | None = None,
) -> Workflow:
    """不联网，按想法和参考图生成一份结构化计划。"""
    references = list(references or [])
    lang = language if language in {"zh", "en"} else detect_language(idea)
    duration, requested = parse_duration(idea)
    if duration_override is not None:
        requested = int(duration_override)
        duration = max(6, min(requested, 120))
    title = title_from_idea(idea, lang)
    brief = brief_from_idea(idea)
    annotated = _annotate(references, idea)
    show_person = bool(_SHOW_PERSON.search(idea)) or any(role == "character" for _, role, _ in annotated)
    face_lock = any(role == "character" for _, role, _ in annotated)
    has_style = any(role == "style" for _, role, _ in annotated)
    style = _style_bible(idea, lang, has_style)

    schedule = _allocate(duration, _BEAT_WEIGHTS[_shot_count(duration)])
    shots: list[Shot] = []
    for index, (beat_name, seconds) in enumerate(schedule, start=1):
        variant = beat_name
        if beat_name == "use":
            if face_lock:
                variant = "use_locked"
            elif show_person:
                variant = "use_human"
            else:
                variant = "use_object"
        fields = _BEATS[variant][lang]
        logical = _logical_beat(variant)
        chosen = _choose_references(logical, annotated, show_person)
        usage = _usage_text(logical, chosen, lang)
        roles = {role for _, role, _ in chosen}
        anonymous = variant == "use_human"
        description = fields["description"].format(brief=brief)
        shot = Shot(
            id=index,
            duration=seconds,
            description=description,
            shot_type=fields["shot_type"],
            camera=fields["camera"],
            lighting=fields["lighting"],
            motion=fields["motion"],
            style=style,
            reference_ids=[ref.id for ref, _, _ in chosen],
            reference_usage=usage,
            image_prompt=_image_prompt(lang, brief, fields, style, usage),
            video_prompt=_video_prompt(lang, brief, seconds, fields, usage, index - 1),
            negative_prompt=_negative(lang, roles, anonymous),
        )
        shots.append(shot)

    _cover_missing_references(shots, annotated, lang)
    # 补进提示词之后，负面词也补上对应角色，避免只在用法里提到、约束里却没有。
    for shot in shots:
        roles = {role for ref, role, _ in annotated if ref.id in shot.reference_ids}
        anonymous = ("不给可辨认的陌生人正脸" in shot.description) or (
            "No identifiable stranger" in shot.description
        )
        shot.negative_prompt = _negative(lang, roles, anonymous)

    script = _render_script(lang, title, duration, requested, brief, style, annotated, shots)
    storyboard = _render_storyboard(lang, shots)
    prompts = _render_prompts(lang, shots)
    plan = _render_plan(lang, style, shots, references, sent=False)
    total = round(sum(shot.duration for shot in shots), 1)
    return Workflow(
        title=title,
        total_duration=total,
        shots=shots,
        references=references,
        style_bible=style,
        generation_plan=plan,
        planner="local",
        planner_note=_local_planner_note(lang),
        raw_script=script,
        raw_storyboard=storyboard,
        raw_prompts=prompts,
    )


def _extract_json(text: str) -> dict:
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    raw = fenced.group(1) if fenced else text
    start = raw.find("{")
    end = raw.rfind("}")
    if start < 0 or end < start:
        raise ValueError("planning response did not contain a JSON object")
    return json.loads(raw[start : end + 1])


def _message_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                parts.append(str(item.get("text") or ""))
        return "\n".join(part for part in parts if part)
    return str(content)


def _safe_error(exc: BaseException) -> str:
    text = str(exc)
    secret = os.getenv("GROK_API_KEY", "")
    if secret:
        text = text.replace(secret, "***")
    text = re.sub(r"Bearer\s+\S+", "Bearer ***", text)
    return text[:300]


def _fallback_usage(references: list[ReferenceImage], lang: str) -> str:
    bits = []
    for ref in references:
        if lang == "zh":
            bits.append(f"{ref.id}（{ref.filename}）需要在本镜被遵守，不要重新设计图中的主体。")
        else:
            bits.append(f"{ref.id} ({ref.filename}) must be respected in this shot. Do not redesign its subject.")
    return "".join(bits) if lang == "zh" else " ".join(bits)


def ensure_reference_language(workflow: Workflow, references: list[ReferenceImage], idea: str) -> Workflow:
    """模型如果漏掉参考图，把缺失的文件名补进提示词和计划。"""
    workflow.references = references
    if not references:
        return workflow
    lang = detect_language(idea)
    cited_ids: set[str] = set()
    for shot in workflow.shots:
        blob = "\n".join([shot.image_prompt, shot.video_prompt, shot.reference_usage or ""])
        cited = [ref for ref in references if ref.id in blob or ref.filename in blob]
        cited_ids.update(ref.id for ref in cited)
        if cited and not shot.reference_ids:
            shot.reference_ids = [ref.id for ref in cited]
    missing = [ref for ref in references if ref.id not in cited_ids]
    if missing and workflow.shots:
        target = workflow.shots[0]
        extra = _fallback_usage(missing, lang)
        target.reference_usage = f"{target.reference_usage} {extra}".strip()
        target.image_prompt = f"{target.image_prompt} {extra}".strip()
        target.video_prompt = f"{target.video_prompt} {extra}".strip()
        for ref in missing:
            if ref.id not in target.reference_ids:
                target.reference_ids.append(ref.id)
    plan = workflow.generation_plan or ""
    if not all(ref.filename in plan for ref in references):
        extra_plan = _render_plan(
            lang, workflow.style_bible, workflow.shots, references, sent=True
        )
        workflow.generation_plan = f"{plan}\n{extra_plan}".strip()
    return workflow


class VideoAgent:
    """编排剧本、分镜和提示词。

    ``api_key`` 为空时只用本地规划器。
    有密钥时，``build_grok_request`` 会把参考图放进对话内容再发送。
    """

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
    ):
        load_dotenv(override=False)
        if api_key is None:
            self.api_key = planning_api_key()
        else:
            self.api_key = api_key.strip()
        self.base_url = (base_url or os.getenv("GROK_BASE_URL") or "https://api.x.ai/v1").rstrip("/")
        self.model = (model or os.getenv("GROK_MODEL") or "grok-4").strip()
        self.last_request_summaries: list[dict] = []

    def build_grok_request(
        self,
        system: str,
        user: str,
        references: list[ReferenceImage] | None = None,
    ) -> dict:
        """组装规划对话。参考图以 image_url 放进用户内容，密钥不进请求体。"""
        content: list[dict] = [{"type": "text", "text": user}]
        for ref in references or []:
            data_url = reference_data_url(ref)
            content.append(
                {
                    "type": "text",
                    "text": (
                        f"[reference {ref.id} filename={ref.filename} "
                        f"role={ref.role or 'auto'} mime={ref.mime_type}]"
                    ),
                }
            )
            if data_url is None:
                content.append(
                    {
                        "type": "text",
                        "text": f"[reference {ref.id} file missing on disk; follow the filename in the text]",
                    }
                )
                continue
            content.append({"type": "image_url", "image_url": {"url": data_url}})
        return {
            "model": self.model,
            "temperature": 0.4,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": content},
            ],
        }

    def create_workflow(
        self,
        idea: str,
        references: list[ReferenceImage] | None = None,
        *,
        duration_override: int | None = None,
        language: str | None = None,
    ) -> Workflow:
        references = self._coerce_references(references)
        if not self.api_key:
            return build_local_workflow(
                idea,
                references,
                duration_override=duration_override,
                language=language,
            )
        # The story text stays the user's idea. Duration and language are extra
        # instructions for the planning chat, so they do not become the subject line.
        grok_idea = idea
        if language == "zh":
            grok_idea = grok_idea.rstrip() + "\n\n请用中文写计划。"
        elif language == "en":
            grok_idea = grok_idea.rstrip() + "\n\nWrite the plan in English."
        if duration_override is not None:
            grok_idea = grok_idea.rstrip() + f"\n\nTarget duration: {int(duration_override)} seconds."
        try:
            return self._create_via_grok(grok_idea, references)
        except Exception as exc:
            workflow = build_local_workflow(
                idea,
                references,
                duration_override=duration_override,
                language=language,
            )
            workflow.used_fallback = True
            workflow.planner = "local"
            lang = language if language in {"zh", "en"} else detect_language(idea)
            reason = _safe_error(exc)
            if self.api_key:
                reason = reason.replace(self.api_key, "***")
            if lang == "zh":
                workflow.planner_note = (
                    f"Grok 规划请求没有成功（{reason}），已改用本地规划器。参考图仍写在提示词里。没有渲染视频。"
                )
            else:
                workflow.planner_note = (
                    f"The Grok planning request failed ({reason}). Fell back to the local planner. "
                    "Reference images remain in the prompts. No video was rendered."
                )
            workflow.generation_plan = _render_plan(
                lang, workflow.style_bible, workflow.shots, references, sent=False
            )
            return workflow

    def _coerce_references(self, references: list[ReferenceImage] | None) -> list[ReferenceImage]:
        output = []
        for item in references or []:
            if isinstance(item, ReferenceImage):
                output.append(item)
            elif isinstance(item, dict):
                output.append(ReferenceImage(**item))
            else:
                raise TypeError("references must be ReferenceImage objects")
        return output

    def _create_via_grok(self, idea: str, references: list[ReferenceImage]) -> Workflow:
        self.last_request_summaries = []
        ref_block = format_reference_block(references)
        script = self._chat(SCRIPT_SYSTEM, fill(SCRIPT_USER, idea=idea, references=ref_block), references, "script")
        storyboard = self._chat(
            STORYBOARD_SYSTEM,
            fill(STORYBOARD_USER, script=script, references=ref_block),
            references,
            "storyboard",
        )
        prompts = self._chat(
            PROMPT_SYSTEM,
            fill(PROMPT_USER, storyboard=storyboard, references=ref_block),
            references,
            "prompts",
        )
        raw_workflow = self._chat(
            WORKFLOW_SYSTEM,
            fill(
                WORKFLOW_USER,
                idea=idea,
                script=script,
                storyboard=storyboard,
                prompts=prompts,
                references=ref_block,
            ),
            references,
            "workflow",
        )
        workflow = Workflow(**_extract_json(raw_workflow))
        workflow.raw_script = script
        workflow.raw_storyboard = storyboard
        workflow.raw_prompts = prompts
        workflow.planner = "grok"
        workflow.used_fallback = False
        ensure_reference_language(workflow, references, idea)
        lang = detect_language(idea)
        if lang == "zh":
            workflow.planner_note = (
                f"规划文本来自 Grok（模型 {self.model}）。参考图已放进规划请求。没有调用视频生成接口。"
            )
        else:
            workflow.planner_note = (
                f"Planning text came from Grok (model {self.model}). Reference images were included in the planning request. "
                "No video API was called."
            )
        return workflow

    def _chat(self, system: str, user: str, references: list[ReferenceImage], stage: str) -> str:
        request = self.build_grok_request(system, user, references)
        image_parts = 0
        user_content = request["messages"][1]["content"]
        if isinstance(user_content, list):
            image_parts = sum(1 for part in user_content if part.get("type") == "image_url")
        self.last_request_summaries.append(
            {
                "stage": stage,
                "model": self.model,
                "endpoint": f"{self.base_url}/chat/completions",
                "image_parts": image_parts,
                "filenames": [ref.filename for ref in references],
                "sent": True,
            }
        )
        return self._post_grok(request)

    def _post_grok(self, request: dict) -> str:
        """唯一的网络调用：OpenAI 兼容的对话接口。不是视频生成。"""
        payload = json.dumps(request).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=90) as response:
                body = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"Grok HTTP {exc.code}: {detail}") from exc
        try:
            return _message_text(body["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError("Grok response did not include message content") from exc
