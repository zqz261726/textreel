"""数据模型。

工作流描述剧本、分镜、提示词和参考图用法。
``MediaReport`` 只在真正发起图像或视频请求之后出现。
``rendered`` 为真表示请求的文件已经写到磁盘，不表示整份分镜已被剪成成片。
这里不保存图像字节，也不保存 API 密钥。
"""

from typing import List, Optional

from pydantic import BaseModel, Field


class ReferenceImage(BaseModel):
    """会话里的一张参考图。

    ``path`` 是本机文件，供预留的规划接口读取。
    导出的工作流只带这个路径和用途，不带图片内容。
    """

    id: str
    filename: str
    mime_type: str = "image/png"
    role: str = "auto"
    path: str = ""
    note: str = ""


class Shot(BaseModel):
    id: int
    duration: float
    description: str
    image_prompt: str
    video_prompt: str
    negative_prompt: Optional[str] = ""
    shot_type: str = ""
    camera: str = ""
    lighting: str = ""
    motion: str = ""
    style: str = ""
    reference_ids: List[str] = Field(default_factory=list)
    reference_usage: str = ""


class MediaFile(BaseModel):
    """一个已经写到磁盘的图像或视频文件。"""

    kind: str
    path: str
    shot_id: Optional[int] = None
    provider: str = ""
    model: str = ""


class MediaReport(BaseModel):
    """这次有没有真正生成图像或视频。

    ``rendered`` 只在所请求的种类都成功落盘时为真。
    失败或只完成一部分时它保持假，计划本身仍在。
    """

    requested: str = "none"
    status: str = "not_requested"
    rendered: bool = False
    image_rendered: bool = False
    video_rendered: bool = False
    note: str = ""
    error: str = ""
    files: List[MediaFile] = Field(default_factory=list)


class Workflow(BaseModel):
    title: str
    total_duration: float
    shots: List[Shot]
    references: List[ReferenceImage] = Field(default_factory=list)
    style_bible: str = ""
    generation_plan: str = ""
    planner: str = "local"
    planner_note: str = ""
    used_fallback: bool = False
    raw_script: Optional[str] = None
    raw_storyboard: Optional[str] = None
    raw_prompts: Optional[str] = None
    media: Optional[MediaReport] = None
