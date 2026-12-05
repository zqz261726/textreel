"""数据模型。

工作流只描述规划结果：剧本、分镜、提示词、参考图用法。
这里不保存图像字节，也不表示视频已经生成。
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
