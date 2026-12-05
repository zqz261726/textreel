"""Streamlit 主界面。"""

import re
import uuid
from pathlib import Path

import streamlit as st

from shotwright.engine import VideoAgent, save_reference_file
from shotwright.jobs import plan_job
from shotwright.keys import planning_api_key
from shotwright.models import ReferenceImage

SESSION_ROOT = Path.cwd() / ".session_refs"
ROLE_OPTIONS = [
    ("auto", "自动判断 · Auto"),
    ("product", "产品外观 · Product"),
    ("character", "角色人物 · Character"),
    ("style", "风格帧 · Style"),
    ("scene", "场景 · Scene"),
    ("other", "其他 · Other"),
]
ROLE_LABELS = dict(ROLE_OPTIONS)


def _init_state() -> None:
    st.session_state.setdefault("session_id", uuid.uuid4().hex[:12])
    st.session_state.setdefault("references", [])
    st.session_state.setdefault("removed_keys", [])


def _session_dir() -> Path:
    path = SESSION_ROOT / st.session_state.session_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def _ingest(files) -> None:
    if not files:
        st.session_state.removed_keys = []
        return
    removed = set(st.session_state.removed_keys)
    known = {(item["filename"], item["size"]) for item in st.session_state.references}
    ids = [item["id"] for item in st.session_state.references]
    for uploaded in files:
        key = f"{uploaded.name}::{uploaded.size}"
        if key in removed or (uploaded.name, uploaded.size) in known:
            continue
        saved = save_reference_file(
            _session_dir(),
            filename=uploaded.name,
            data=uploaded.getvalue(),
            mime_type=uploaded.type or "",
            role="auto",
            existing_ids=ids,
        )
        st.session_state.references.append(
            {
                "id": saved.id,
                "filename": saved.filename,
                "size": uploaded.size,
                "mime_type": saved.mime_type,
                "role": "auto",
                "path": saved.path,
            }
        )
        known.add((saved.filename, uploaded.size))
        ids.append(saved.id)


def _remove_reference(ref_id: str) -> None:
    kept = []
    for item in st.session_state.references:
        if item["id"] != ref_id:
            kept.append(item)
            continue
        st.session_state.removed_keys.append(f"{item['filename']}::{item['size']}")
        try:
            Path(item["path"]).unlink(missing_ok=True)
        except OSError:
            pass
    st.session_state.references = kept


def _current_references() -> list[ReferenceImage]:
    return [
        ReferenceImage(
            id=item["id"],
            filename=item["filename"],
            mime_type=item["mime_type"],
            role=item["role"],
            path=item["path"],
        )
        for item in st.session_state.references
    ]


def _reference_signature(references: list[ReferenceImage]) -> tuple:
    return tuple((ref.id, ref.role, ref.filename, ref.path) for ref in references)


def _download_name(title: str) -> str:
    cleaned = re.sub(r"[^\w\-]+", "_", title, flags=re.UNICODE).strip("_")
    return f"{cleaned or 'workflow'}_workflow.json"


def _render_reference_cards() -> None:
    references = st.session_state.references
    if not references:
        st.caption("还没有参考图。不上传也可以生成；上传后，每个镜头会写明用哪张图、锁住什么。")
        return
    st.caption("这些图保存在本次会话里。改用途之后，需要再点一次「开始创作」，提示词才会更新。")
    for item in references:
        with st.container(border=True):
            preview, meta = st.columns([1, 2])
            with preview:
                if item["path"] and Path(item["path"]).is_file():
                    st.image(item["path"], width=120)
            with meta:
                st.markdown(f"**{item['id']}**  \n{item['filename']}")
                current = item["role"] if item["role"] in ROLE_LABELS else "auto"
                selected = st.selectbox(
                    "这张图用来锁定什么",
                    options=[key for key, _ in ROLE_OPTIONS],
                    index=[key for key, _ in ROLE_OPTIONS].index(current),
                    format_func=lambda key: ROLE_LABELS[key],
                    key=f"role_{item['id']}",
                )
                item["role"] = selected
                if st.button("移除", key=f"remove_{item['id']}"):
                    _remove_reference(item["id"])
                    st.rerun()


def _render_shot_references(workflow, shot) -> None:
    matched = [ref for ref in workflow.references if ref.id in shot.reference_ids]
    if not matched:
        return
    columns = st.columns(min(len(matched), 4))
    for column, ref in zip(columns, matched):
        if ref.path and Path(ref.path).is_file():
            column.image(ref.path, caption=f"{ref.id} · {ref.filename}", width=140)


def _render_workflow(workflow, references: list[ReferenceImage]) -> None:
    media = workflow.media
    if media and media.status not in {"not_requested"}:
        _render_generation_status(media)
    elif workflow.used_fallback:
        st.warning(workflow.planner_note)
    else:
        st.success("工作流生成完成")
        st.caption(workflow.planner_note)

    stored_idea = st.session_state.get("workflow_idea", "")
    if stored_idea:
        st.caption(f"这次计划对应的想法：{stored_idea}")
    if _reference_signature(references) != st.session_state.get("workflow_ref_sig"):
        st.warning("参考图或用途有变化。再点一次「开始创作」，新的设定才会写进提示词。")

    overview, script_tab, storyboard_tab, plan_tab, export_tab = st.tabs(
        ["工作流总览", "剧本", "分镜", "参考图与计划", "导出"]
    )

    with overview:
        st.subheader(workflow.title)
        duration_col, shot_col, ref_col = st.columns(3)
        duration_col.metric("总时长", f"{workflow.total_duration:g} 秒")
        shot_col.metric("镜头", len(workflow.shots))
        ref_col.metric("参考图", len(workflow.references))
        if workflow.style_bible:
            st.markdown(f"**全片风格** {workflow.style_bible}")
        for shot in workflow.shots:
            label = f"镜头 {shot.id} · {shot.shot_type or '未标注景别'} · {shot.duration:g} 秒"
            with st.expander(label):
                st.write(shot.description)
                for name, value in (
                    ("景别 / Shot type", shot.shot_type),
                    ("机位 / Camera", shot.camera),
                    ("光线 / Lighting", shot.lighting),
                    ("运动 / Motion", shot.motion),
                    ("参考图用法 / Reference use", shot.reference_usage),
                ):
                    if value:
                        st.markdown(f"**{name}** {value}")
                _render_shot_references(workflow, shot)
                st.markdown("**图像提示词 / Image prompt**")
                st.code(shot.image_prompt, language="text", wrap_lines=True)
                st.markdown("**视频提示词 / Video prompt**")
                st.code(shot.video_prompt, language="text", wrap_lines=True)
                if shot.negative_prompt:
                    st.caption(f"负面与约束 / Negative：{shot.negative_prompt}")

    with script_tab:
        if workflow.raw_script:
            st.markdown(workflow.raw_script)
        else:
            st.info("剧本内容已整合到工作流中")

    with storyboard_tab:
        if workflow.raw_storyboard:
            st.markdown(workflow.raw_storyboard)
        else:
            st.info("分镜已结构化展示在总览中")

    with plan_tab:
        st.markdown(_plan_caption(workflow))
        if workflow.references:
            columns = st.columns(min(len(workflow.references), 4))
            for column, ref in zip(columns, workflow.references):
                with column:
                    if ref.path and Path(ref.path).is_file():
                        st.image(ref.path, width=160)
                    st.caption(f"{ref.id} · {ROLE_LABELS.get(ref.role, ref.role)} · {ref.filename}")
        else:
            st.info("这次没有参考图。提示词里不会编造参考文件名。")
        if workflow.generation_plan:
            st.markdown(workflow.generation_plan)

    with export_tab:
        st.download_button(
            label="下载工作流 JSON",
            data=workflow.model_dump_json(indent=2),
            file_name=_download_name(workflow.title),
            mime="application/json",
        )
        st.json(workflow.model_dump())


def main() -> None:
    st.set_page_config(page_title="Shotwright", page_icon="🎬", layout="wide")
    _init_state()
    st.title("Shotwright")
    st.caption("短片规划 · 剧本、分镜、提示词、参考图一致性 · Script, storyboard, prompts")
    st.markdown(
        "输入一个想法，规划器会完成：**剧本 → 分镜 → 提示词 → 参考图用法**。"
        "可以附上产品、角色或风格帧。默认在本地编排，不会假装已经生成视频。"
    )

    probe = VideoAgent()
    if planning_api_key():
        st.caption(
            "已检测到 XAI_API_KEY 或 GROK_API_KEY。"
            "默认只写计划，不会上传参考图。"
            f"选择生成图像或视频后，才会调用 xAI 的图像/视频接口。规划对话模型是 {probe.model}。"
        )
    else:
        st.caption("未配置 XAI_API_KEY 或 GROK_API_KEY。本地规划器会把参考图写进提示词和生成计划，图片不会上传。")

    idea_col, ref_col = st.columns([3, 2], gap="large")
    with idea_col:
        idea = st.text_area(
            "描述你想做的视频",
            placeholder="例如：做一个 30 秒的智能家居宣传视频，展现语音控制带来的轻松生活",
            height=160,
        )
    with ref_col:
        uploads = st.file_uploader(
            "参考图",
            type=["png", "jpg", "jpeg", "webp"],
            accept_multiple_files=True,
            help="产品、角色或风格帧。png / jpg / webp。图会进入分镜提示词，并放进预留的 Grok 规划请求。",
        )
        _ingest(uploads)
        _render_reference_cards()

    mode_label = st.selectbox(
        "生成 / Generate",
        [
            "只规划 · Plan only",
            "图像 · Images",
            "视频 · Video",
            "图像和视频 · Images and video",
        ],
        help="默认只写计划。图像和视频会调用 xAI 接口，并需要 XAI_API_KEY 或 GROK_API_KEY。",
    )
    mode = {
        "只规划 · Plan only": "none",
        "图像 · Images": "images",
        "视频 · Video": "video",
        "图像和视频 · Images and video": "both",
    }[mode_label]
    generate = st.button("开始创作" if mode == "none" else "开始创作并生成", type="primary")
    references = _current_references()

    if generate and idea.strip():
        spinner = "正在编排剧本、分镜和提示词…" if mode == "none" else "正在编排，并请求图像或视频。这一步可能要几分钟…"
        with st.spinner(spinner):
            workflow, _written = plan_job(
                idea.strip(),
                references,
                provider="auto",
                generate=mode,
                output_dir=_session_dir() / "job" if mode != "none" else None,
            )
        st.session_state.workflow = workflow
        st.session_state.workflow_idea = idea.strip()
        st.session_state.workflow_ref_sig = _reference_signature(references)
    elif generate:
        st.warning("请先输入视频想法")

    if st.session_state.get("workflow") is not None:
        _render_workflow(st.session_state.workflow, references)

    st.divider()
    st.caption(_footer(st.session_state.get("workflow")))


def _plan_caption(workflow) -> str:
    media = workflow.media
    if media is None or media.status == "not_requested":
        return "下面是参考图会怎样进入计划。当前结果是提示词和工作流，不是渲染好的视频。"
    if media.video_rendered:
        return "已保存一个镜头的视频文件。它不是把全部分镜剪成的成片。计划正文仍在下面。"
    if media.image_rendered:
        return "已保存图像文件。没有视频文件。计划正文仍在下面。"
    return "生成没有完成。下面仍是计划，不是成片。"


def _render_generation_status(media) -> None:
    """Show generation outcome above the tabs, once."""
    if media.rendered:
        st.success(media.note)
    elif media.error:
        st.error(media.error)
    elif media.note:
        st.warning(media.note)
    for item in media.files:
        path = Path(item.path)
        if not path.is_file():
            continue
        if item.kind == "image":
            st.image(str(path), caption=f"镜头 {item.shot_id} · 已保存的图像")
        elif item.kind == "video":
            st.video(str(path))
            st.caption(f"镜头 {item.shot_id} · 已保存的视频。这不是全片剪辑。")


def _footer(workflow) -> str:
    media = getattr(workflow, "media", None)
    if media and media.video_rendered:
        return "Shotwright 保存了一个镜头的视频。其余镜头仍只是计划，不是成片。"
    if media and media.image_rendered and not media.video_rendered:
        return "Shotwright 保存了图像。没有视频文件。"
    if media and media.status in {"failed", "partial"}:
        return "生成没有完成。页面上的剧本和分镜仍是计划，不是成片。"
    return "默认只输出规划结果。选择生成图像或视频后，才会调用 xAI 的图像和视频接口。"


if __name__ == "__main__":
    main()
