# Grok Agent Video Creator

一个 Agent 驱动的短视频规划工具。输入一个想法，它会整理出剧本、分镜、每个镜头的提示词，以及这些镜头该怎样使用参考图。

默认在本地完成编排，**不会渲染图像或视频**。Grok 的对话接口已经留好：配置密钥后，规划请求会带上参考图。那个接口只负责写计划，项目里没有接视频生成接口。

## English overview

This is a planning prototype. A user gives an idea and optional reference images (product, character, style, or scene). The app writes a screenplay, a storyboard, image prompts, video prompts, and a shot-by-shot note of which file locks appearance or style.

With no API key, a local planner does that work and nothing is uploaded. With `GROK_API_KEY`, the same instructions and image files are sent to a Grok chat-completions endpoint for planning only. The app still does not render video.

## 项目结构

```
├── README.md
├── requirements.txt
├── .env.example
├── app.py          # Streamlit 界面
├── agent.py        # 本地规划器 + 预留的 Grok 规划请求
├── models.py       # 工作流、镜头、参考图
├── prompts.py      # 中英双语规划提示词
└── tests/test_workflow.py
```

## 运行

在仓库根目录：

```bash
pip install -r requirements.txt
streamlit run app.py
```

然后在浏览器里打开 Streamlit 给出的本地地址。

可选：复制 `.env.example` 为 `.env`。密钥留空就是本地规划器。

```bash
cp .env.example .env
```

## 参考图

1. 在右侧上传一张或多张 png / jpg / webp。产品图、角色图、风格帧、场景图都可以。
2. 每张图选择用途。选「自动判断」时，第一张按产品（想法明显在写角色时按人物），第二张按风格，第三张按场景。
3. 图片会保存在这次 Streamlit 会话的 `.session_refs/` 目录里，并在页面上显示预览。可以移除。这个目录已在 `.gitignore` 里。
4. 点击「开始创作」。

参考图会进入结果，而不是只停在预览里：

- 剧本的「视觉一致性」写明每张图锁什么、用在哪些镜头。
- 分镜写明该镜头的用法。产品图锁外形、比例、颜色和标志；角色图锁五官、发型和服装；风格图只锁色调、对比和质感；场景图锁空间。
- 图像提示词和视频提示词都带「参考锁定」，并重复文件名，避免镜头之间换产品或换人。
- 负面约束会按用到的图增加，例如不要重新设计产品、不要换脸。
- 「参考图与计划」列出以后若接入图像或视频模型，每个镜头应附上哪些文件。这里不写帧率、种子或接口参数，因为生成模型还没有接上。
- 导出的 JSON 带参考图 id、文件名、用途和本机路径，不带图片字节。

改了图片或用途之后，需要再点一次「开始创作」，提示词才会更新。

不上传也可以生成。没有参考图时，提示词会明确写「不要编造参考文件名」。

## 提示词

`prompts.py` 里是四步规划指令：剧本、分镜、提示词、工作流 JSON。系统指令要求：

- 跟随用户的语言。中文想法用中文写，英文想法用英文写。
- 每个镜头分开写景别、构图、机位、光线、主体运动，并和参考图的锁定方式放在一起。
- 图像提示词和视频提示词使用同一条参考锁定，避免身份或产品外形漂移。
- 只做计划。不声称画面已经生成，也不编造视频接口参数。

本地规划器按同一套字段产出结果，所以不配置密钥时，界面上看到的提示词也已经包含这些信息。它是规则编排，不是在线模型。

## 预留的 Grok 规划请求

`VideoAgent.build_grok_request` 把系统指令、用户文本，以及每张参考图的 `image_url`（本地文件的 data URL）放进对话请求。密钥只放在 `Authorization` 头里，不进请求体。

设置这些环境变量后，四步规划都会发送：

| 变量 | 作用 |
| --- | --- |
| `GROK_API_KEY` | 有值才发送。空着则只用本地规划器 |
| `GROK_BASE_URL` | 默认 `https://api.x.ai/v1` |
| `GROK_MODEL` | 默认 `grok-4`。改成当前账号可用的模型名 |

请求失败时会退回本地规划器，并在页面上说明失败，不会假装规划来自 Grok。

这不是视频生成接口。接上真实的图像或视频模型仍然是后续工作。

## 测试

```bash
python -m unittest tests.test_workflow.py
```

## 适合作为 Grok for Builders 材料时可以怎么说

这个原型演示的是规划 Agent：一个想法进来，参考图作为外观和风格约束，输出可交给后续模型的剧本、分镜和提示词。Grok 对话接口是预留的规划入口，参考图会放进请求；默认路径完全本地，不渲染成片。
