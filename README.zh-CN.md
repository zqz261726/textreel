# TextReel

[English](README.md) | [简体中文](README.zh-CN.md)

**TextReel** 是面向人与 Agent 的开源短片**规划**工具。输入一个创意和可选参考图，它会写出剧本、分镜、图像提示词、视频提示词和生成计划。**默认不渲染**。只有在你主动请求生成、且官方 xAI 调用成功时，才会保存图像或视频文件。没有真正生成时，`rendered` 保持为 `false`。

> **不是那个 iOS App。** App Store 上另有一款同名产品 TextReel（TextReel-Text Video Maker）。本仓库是独立的规划器，拥有自己的界面、品牌与资源，不会冒充或抄袭该 App。

任何能启动本地 stdio MCP 服务并读取 skill 文件的 Agent 都可以安装使用 TextReel，包括 Cursor、Claude Code、Codex、Grok Build，以及一等公民支持的 **Grok Bot**。

**仓库：** [github.com/zqz261726/textreel](https://github.com/zqz261726/textreel) · **版本：** 0.1.0 · **许可证：** MIT

## 目录

- [是什么 / 不是什么](#是什么--不是什么)
- [功能特性](#功能特性)
- [快速开始](#快速开始)
- [参考图](#参考图)
- [Agent 安装](#agent-安装)
- [MCP](#mcp)
- [环境变量](#环境变量)
- [在线探测](#在线探测)
- [测试](#测试)
- [包名与发布状态](#包名与发布状态)
- [仓库目录说明](#仓库目录说明)
- [参与贡献](#参与贡献)
- [许可证](#许可证)

## 是什么 / 不是什么

| 是 | 不是 |
| --- | --- |
| 本地短片**规划器**（剧本、分镜、提示词、计划） | 成片剪辑器或自动成片工具 |
| 默认离线；没有 API Key 也能规划 | 必须注册账号的托管 SaaS |
| 可选的官方 xAI 图像 / 视频生成（需主动请求） | 会伪造媒体文件的包装器 |
| 面向任意 Agent 的 stdio MCP + skill，含 Grok Bot | 无关的 iOS / App Store TextReel 应用 |
| 视频生成成功时得到**一条**英雄镜头片段 | 把整份分镜剪成一部完整影片 |

## 功能特性

- **本地规划器** — 根据创意写出剧本、分镜、图像/视频提示词与生成计划。
- **参考图角色** — `product`、`character`、`style`、`scene`、`other`、`auto`；会写入提示词与计划。
- **可选 Grok 规划对话** — 设置 `XAI_API_KEY` 或 `GROK_API_KEY` 时会附带参考图；失败则回退本地规划。
- **可选媒体生成** — 图像：`POST /v1/images/generations` 或 `/v1/images/edits`（`grok-imagine-image-2.0`）；视频：`POST /v1/videos/generations` 并轮询（`grok-imagine-video-1.5`）。成功时保存一条英雄镜头片段，不是整片剪辑。无 Key 或调用失败时 `rendered` 保持 false。
- **CLI** — `plan`、`generate`、`live-test`、`mcp`、`ui`、`setup`、`doctor`。
- **Stdio MCP** — 工具 `plan_film`、`generate_media`、`list_providers`（兼容旧版 initialize 与 2026-07-28 `_meta`）。
- **Agent 一键注册** — `textreel setup --yes` 写入 Cursor / Claude Code / Codex / Grok Build，以及 Grok Bot 的 skill 与 Command 连接卡。命令中不放 API Key。
- **Streamlit 界面** — 上传参考图、规划，并可按需生成。

## 快速开始

以下命令在本仓库检出目录即可使用，**不依赖**已发布的 PyPI / npm 包。

```bash
python3 -m pip install -e ".[ui]"
python3 -m textreel plan \
  --idea "做一个 20 秒的陶瓷杯短片" \
  --reference cup.png:product \
  --reference grade.png:style \
  --out ./textreel-out
```

会写出：

| 文件 | 内容 |
| --- | --- |
| `workflow.json` | 结构化计划（含本地参考图路径） |
| `script.md` | 标题、大纲、一致性说明 |
| `storyboard.md` | 镜头类型、机位、灯光、运动、参考图用法 |
| `prompts.md` | 每镜的图像 / 视频 / 负向提示词 |
| `generation-plan.md` | 哪个文件锁定哪一镜；若执行过生成，结果写在计划上方 |

```bash
python3 -m textreel plan \
  --idea "做一个 20 秒的陶瓷杯短片" \
  --reference cup.png:product \
  --generate images \
  --out ./textreel-out
python3 -m textreel generate --out ./textreel-out --generate video
python3 -m textreel --version
python3 -m textreel ui
python3 -m streamlit run app.py
```

`textreel ui` 与 `streamlit run app.py` 打开同一页面。不设 API Key 即可离线规划。默认 `--generate none`。只有需要规划对话或媒体生成时，再把 `.env.example` 复制为 `.env`。

`--generate images` 会在 `textreel-out/media/` 下写静帧。有参考图的镜头走 `/v1/images/edits`（`<IMAGE_0>` …）；无参考图走 `/v1/images/generations`。

`--generate video` 为英雄镜头写一条 mp4。时长按镜头长度限制在 1–15 秒，分辨率默认 `480p`。调用失败时，计划和已保存的图像保留，`rendered` 仍为 false。

## 参考图

角色说明：

- `product` — 锁定外形、颜色、材质、标识；英雄镜头不得重新设计该物体。
- `character` — 锁定执行动作的人物。
- `style` — 作用于每一镜的调色、对比与质感。
- `scene` — 锁定场景地点。
- `auto` — 第一张默认当产品（除非创意讲人），第二张风格，第三张场景。

使用 `--reference path` 或 `--reference path:role`（可重复）。文件须存在，格式为 png/jpg/webp，且不超过 20 MB。

## Agent 安装

```bash
python3 -m textreel setup --dry-run
python3 -m textreel setup --yes
python3 -m textreel doctor
```

`--yes` 会为 Cursor、Claude Code、Codex、Grok Build 写入 MCP 与 skill，并为 Grok Bot 写出 skill 与 Command 卡片。可用 `--dry-run` 预览。该命令不接受 API Key。

| 客户端 | `--yes` 写入内容 |
| --- | --- |
| Cursor | `~/.cursor/mcp.json` 与 `~/.cursor/skills/textreel/SKILL.md` |
| Claude Code | `~/.claude.json` 顶层 `mcpServers.textreel`，以及 `~/.claude/skills/textreel/SKILL.md` |
| Codex | `~/.codex/config.toml` 中 `[mcp_servers.textreel]`，以及 `~/.agents/skills/textreel/SKILL.md` |
| Grok Build | `~/.grok/config.toml` 中 `[mcp_servers.textreel]`，以及 `~/.agents/skills/textreel/SKILL.md` |
| Grok Bot | `~/.textreel/grok-bot/SKILL.md` 与 `connector.json`，以及 `~/.agents/skills/textreel/SKILL.md` |

服务命令为绝对解释器路径 + `-m textreel.mcp_server`。已有文件会备份一次为 `<name>.textreel-backup`。若已有 `textreel` 条目但不指向本项目，除非加 `--force` 否则不会覆盖。拒绝通过符号链接写入。

### 其他任意 Agent

- **Command：** `python3`
- **Arguments：** `-m`，`textreel.mcp_server`
- **Skill：** `textreel/skill/SKILL.md`

工具：`plan_film`、`generate_media`、`list_providers`。没有 `XAI_API_KEY` / `GROK_API_KEY` 时只做规划，`rendered` 保持 false。

### Grok Bot

Grok Bot 是一等客户端。连接器跑在 Bot 电脑上。文档：[电脑与应用](https://docs.x.ai/grok-bot/computer-and-apps)、[MCP](https://docs.x.ai/grok-bot/mcp)、[技能](https://docs.x.ai/grok-bot/skills-routines-and-automations)。

请将检出放在 `/workspace/textreel`（电脑更新后仍保留）。Update / Recover / Reset 之后需重新安装：

```bash
python3 -m pip install -e /workspace/textreel
```

桌面端：**Connect apps → Add a custom connector → Add plugin**。

| 字段 | 在 PyPI + npm 发布前的值 |
| --- | --- |
| Name | `textreel` |
| Type | Command |
| Command | `python3` |
| Arguments | `-m textreel.mcp_server` |

同一台电脑也可使用 Arguments `/workspace/textreel/bin/textreel-mcp`。两个包都发布后：Command `npx`，Arguments `-y textreel mcp`。

请让 Bot 将 `textreel/skill/SKILL.md` 存为名为 `textreel` 的私有 skill。不要把 API Key 写进命令或参数。无 Key 时工具只规划。

## MCP

```bash
python3 -m textreel mcp
```

协议：旧版 initialize（`2025-11-25`）与按请求 `_meta`（`2026-07-28`，含 `server/discover`）。stdout 仅输出 JSON-RPC。

- `plan_film` — 必填 `idea`。可选 `references`、`constraints`、`duration_seconds`（6–120）、`language`、`provider`、`generate`（默认 `none`）、`output_dir`。
- `generate_media` — `output_dir` + `generate` 为 `images` / `video` / `both`。
- `list_providers` — `local` 只规划；`grok` 为规划对话；`grok-image` / `grok-video` 的 `renders_media` 为 true；仅当设置了 Key 时 `connected` 为 true。列出提供方不会渲染。

无 Key 时使用 `provider: grok` 会返回 `isError: true`。无 Key 或生成失败时保留计划，`rendered` 为 false，并返回 `isError: true`。结果含路径，不含图像字节或 Key。

## 环境变量

| 变量 | 作用 |
| --- | --- |
| `XAI_API_KEY` | 官方 xAI Key，用于规划对话与媒体生成 |
| `GROK_API_KEY` | 当 `XAI_API_KEY` 未设置时使用 |
| `GROK_BASE_URL` | 默认 `https://api.x.ai/v1` |
| `GROK_MODEL` | 规划模型（默认 `grok-4`） |
| `GROK_IMAGE_MODEL` | 默认 `grok-imagine-image-2.0` |
| `GROK_VIDEO_MODEL` | 默认 `grok-imagine-video-1.5` |
| `GROK_IMAGE_QUALITY` | `low`（默认）、`medium` 或 `auto` |
| `GROK_IMAGE_RESOLUTION` | `1k`（默认）或 `2k` |
| `GROK_VIDEO_RESOLUTION` | `480p`（默认）、`720p` 或 `1080p` |
| `TEXTREEL_PYTHON` | `bin/textreel.js` 使用的解释器 |

Key 仅通过 `Authorization` 发送，并会从错误文本中剔除。

## 在线探测

仅在环境中**已经**有 `XAI_API_KEY` 或 `GROK_API_KEY` 的机器上运行。命令不接受 Key 参数，也不会打印 Key。

```bash
python3 -m textreel live-test --out ./textreel-live
```

一次低质量图像 + 一条 1 秒 `grok-imagine-video-1.5-lite`。退出码 2 = 无 Key；退出码 1 = 调用失败（不会伪造文件）。

## 测试

```bash
python3 -m unittest discover -s tests -v
node --check bin/textreel.js
TEXTREEL_PYTHON=python3 node bin/textreel.js --version
```

## 包名与发布状态

| 名称 | 用途 | 状态 |
| --- | --- | --- |
| TextReel | 显示名 | 本规划器 |
| `textreel` | Python 导入 / PyPI | **尚未发布**（截至 2026-12-06 PyPI 上该名可用） |
| `textreel` | npm 包 / 二进制 | **尚未发布**（截至 2026-12-06 npm 上该名可用） |
| `textreel` | GitHub | **已公开：** [zqz261726/textreel](https://github.com/zqz261726/textreel) |

在 PyPI 与 npm 就绪之前，请使用上方检出目录命令。`npx -y textreel` 目前不会安装本规划器。发布步骤见 [RELEASING.md](RELEASING.md)。

## 仓库目录说明

```
textreel/                 Python 包：规划器、CLI、MCP、UI、skill
  cli.py                  CLI 入口（亦可用 python3 -m textreel）
  mcp_server.py           Stdio MCP（python3 -m textreel.mcp_server）
  engine.py / jobs.py     规划与任务读写
  xai_media.py            官方 xAI 图像/视频客户端
  setup_cmd.py            Agent 注册（setup / doctor）
  skill/SKILL.md          打包用 skill 源文件
  ui.py                   Streamlit 界面
app.py                    streamlit run app.py
agent.py / models.py / prompts.py
                          兼容旧布局的导入
bin/textreel.js           npm bin 包装
bin/textreel-mcp          供 Grok Bot Command 连接器使用的检出启动脚本
tests/                    单元测试（规划、MCP、CLI、媒体 mock）
.agents/skills/textreel/  仓库内可供 Agent 发现的同一份 SKILL.md
.github/                  CI 与 Issue/PR 模板
pyproject.toml            Python 包元数据（版本 0.1.0）
package.json              npm 包装元数据（版本 0.1.0）
CHANGELOG.md              变更说明
CONTRIBUTING.md           贡献指南
RELEASING.md              发布清单（PyPI / npm）
SECURITY.md               安全说明与报告方式
LICENSE                   MIT
.env.example              环境变量示例（不含密钥）
README.md / README.zh-CN.md
                          英文 / 中文产品说明
```

## 参与贡献

见 [CONTRIBUTING.md](CONTRIBUTING.md)。请保持单元测试通过，且不要提交 `.env` 或 API Key。

## 许可证

MIT。见 [LICENSE](LICENSE)。
