# YC · MiniMax H3 视频生成引擎（`yc-h3-engine`）

面向短片创作者与 AI 工作流的 **低成本 MiniMax H3 视频生成执行引擎**，既可以直接作为 **AI Agent Skill** 安装使用，也可以作为独立命令行工具运行。

做 AI 短视频、AI 短剧/漫剧时，商业闭源生视频平台动辄几元到十几元一条，抽卡返工几轮成本就会迅速失控。开源的 **MiniMax H3** 画面质感、人物一致性和原生同期声/音效已经很能打，跑在云端算力平台上**单秒成本能压到 1 毛钱以内**（晨羽 5090 按次生成 5 秒 `1664×928` 准 1080p 视频实测约 **¥0.28–¥0.30**；RunningHub Plus 48GB 约 42.6 积分/5 秒，按会员币折算约 8 分/秒，具体以平台实扣为准）。

本工具把低成本的 MiniMax H3 云端生成做成**免配 ComfyUI 节点、开箱即用、带防超支护栏**的标准化链路：

- **把生视频成本压到 1 毛/秒以内**：支持 **晨羽按次 5090** 与 **RunningHub Plus 48GB** 两个云端渠道，均已内置 **YZ 金鱼文戏（`jinyu-hybrid`）** 与 **武打（`jinyu-combat`）** 公开工作流，无需租整卡、无需配节点、无需自建副本，填好 API Key 就能跑。
- **离线预检与报价，防止 AI 悄悄超支**：提交前零费用校验提示词格式、时间切点、`<Picture N>` / `<Audio N>` / `<Video N>` 素材绑定、媒体流与时长限制，并给出单镜和整批估价，确认后再下单。
- **预算软顶与防重扣**：发单前必须显式传入预算上限（`--max-cny` 或 `--max-points`），并发批跑按「已结算 + 在途预留 + 下一单估价」控量；失败任务**永不自动重提交**。
- **断线续拉与准 1080p 原片验片**：每笔订单落盘幂等断点，断网或超时后通过 `jobs resume / fetch` 续拉原单并记录费用台账；成片经 FFmpeg 双流全片解码与规格校验后原子不覆盖落盘（重名自动递增 `_v2`），不做二次有损压缩，可选提取末帧。
- **零第三方 Python 依赖**：仅需 Python 3.10+ 标准库、FFmpeg / FFprobe，跨平台支持 macOS、Windows 10/11 与 Linux。

---

## 效果示例

1. **一键环境与渠道体检（`doctor`）**：核对本机 Python、FFmpeg/FFprobe、H.264/AAC 编码器与云端 API 连通性。

![环境与渠道体检](docs/images/doctor-check.png)

2. **发单前免费预检与报价确认（`preflight`）**：核对通道、工作流、画幅/分辨率/帧数、预估费用与预算软上限，经确认后才上传素材并提交计费。

![离线预检报价与预算确认](docs/images/preflight-quote.png)

3. **实扣账单、FFmpeg 验片与真实成片交付（`gen`）**：展示预估与实际扣费对比、FFmpeg 验片通过结果与本地成片（示例：晨羽 5090 生成 5 秒 `1664×928` 24fps 视频，实扣 **¥0.2825**）。

![成片交付与实扣费用](docs/images/delivery-result.png)

---

## 适用边界：它做什么、不做什么

| 负责 | 不负责 |
|---|---|
| 校验已有 H3 提示词与参考素材的格式、绑定和通道限制 | 从零创作或改写 H3 提示词（请先搭配 [MiniMax 官方 `h3-prompt-writing`](https://github.com/MiniMax-AI/MiniMax-H3/tree/main/.agents/skills/h3-prompt-writing)） |
| 基于纯文生（`t2v`）或参考素材（`r2v`）离线估价，按确认预算执行单镜或批量出片 | 原生首帧（I2V）、尾帧（L2V）或首尾帧（FL2V）锁帧；后期剪辑、加字幕、AI 换人或自动发布 |
| 断线恢复原单、保留费用流水、FFmpeg 技术验片与末帧提取 | 自动判断画面美观度或字幕错字（成片内容仍需人工复核） |

---

## 渠道与工作流选型

至少开通以下两个渠道之一即可使用（默认优先顺位 `chenyu,runninghub`，可通过 `YC_H3_PROVIDER_ORDER` 调整）：

| 维度 | 晨羽按次（`chenyu`） | RunningHub Plus（`runninghub`） |
|---|---|---|
| 接入方式 | 只需 `CHENYU_API_KEY`，内置「YZ金鱼-MiniMax H3 终极篇-文武双全」公开工作流，开箱即用 | 只需消费级 `RUNNINGHUB_API_KEY`，内置「YZ金鱼-MiniMax H3 终极篇-文武双全」公开工作流，开箱即用 |
| 计费与估价 | 人民币按次结算（默认文戏 5 秒 1.5 MP 约 0.30 元） | 按积分/币消耗（默认 12 步 5 秒约 42.6 积分；可配 `RUNNINGHUB_CNY_PER_POINT` 折算人民币） |
| 时长范围 | 1–15 秒整数 | 0.2–15 秒（支持小数） |
| 画面规格 | 8 种预设画幅 + `megapixels`（0.2–2.0，默认 1.5），支持 `--upscale-2x` | 预设 16:9 / 9:16 / 1:1，或自定义 32 倍数宽高（最长边 1664） |
| 参考素材上限 | 最多 **9 图 + 3 音频**（不支持参考视频） | 最多 **6 图 + 3 音频 + 1 参考视频**（自动规范化为 24fps CFR） |
| 高级参数 | `--upscale-2x`、`--no-music`、`--save-last-frame` | `--steps`、`--seed`、`--mystic-strength`、`--mute-reference-video`、`--no-music`、`--save-last-frame` |
| 默认并发 / 取消 | 默认 10 并发 / 60 在途；不支持 API 取消 | 默认 3 并发；支持 `jobs cancel` |

**工作流选择**：默认 `jinyu-hybrid`（通用文戏/对白/剧情）；高速打斗或强动作镜头切换 `--workflow jinyu-combat`。

> **晨羽双钱包避坑提醒**：晨羽实名认证后即可开通 API Key，账户分为**算力卡**（扣 GPU 推理费）与**现金余额**（创作者费 0.03 元/单固定走现金，不从算力卡扣），两个钱包均须有余额（现金单独充 10 元即够跑几百单）。

详细渠道开通与参数说明见：[晨羽配置手册](references/chenyu.md) · [RunningHub 配置手册](references/runninghub.md)。

---

## 安装方式

### 环境前置要求

- **Python 3.10+**（Windows 可用 `py -3`）：[Python 官网](https://www.python.org/downloads/)
- **FFmpeg + FFprobe**（需含 `libx264` 与 `AAC`）：
  - macOS：`brew install ffmpeg`
  - Windows：`winget install -e --id Gyan.FFmpeg --accept-source-agreements --accept-package-agreements`（装完重启终端）
  - Linux：`sudo apt install ffmpeg` 或从 [FFmpeg 官网](https://ffmpeg.org/download.html) 安装

### 方式 1：作为 AI Agent Skill 安装（推荐）

将本仓库克隆或复制到你的 AI 客户端 Skill 目录即可被自动发现（入口为根目录 [SKILL.md](SKILL.md)）：

```sh
# 通用标准目录（Antigravity / Codex 等）
git clone https://github.com/caoyucheng9510/yc-h3-engine.git ~/.agents/skills/yc-h3-engine

# Claude Code 用户可放到项目或全局 .claude/skills/
git clone https://github.com/caoyucheng9510/yc-h3-engine.git ~/.claude/skills/yc-h3-engine
```

> **可选配套写词技能**：如需由 AI 从自然语言编写 H3 提示词，可另行安装官方 [`h3-prompt-writing`](https://github.com/MiniMax-AI/MiniMax-H3/tree/main/.agents/skills/h3-prompt-writing)（仅拉取 `.agents/skills/h3-prompt-writing` 子目录即可，无需整仓克隆）。

安装后直接用自然语言对 AI 说：
- 「帮我检查一下 H3 生成环境和渠道余额」
- 「我有一段 H3 提示词和两张参考图，先离线预检看看绑定对不对、大概多少钱」
- 「按确认好的 `batch.json` 用晨羽并发跑，预算 2 元，超了就停」
- 「刚才断网了，帮我查一下原单进度并把成片取回来，别重复扣费」

### 方式 2：作为独立命令行工具运行

```sh
git clone https://github.com/caoyucheng9510/yc-h3-engine.git
cd yc-h3-engine
python3 scripts/h3.py --help
```

---

## 3 分钟快速上手

### 第 1 步：配置渠道密钥

推荐在本地终端交互式初始化（密钥输入不回显，默认加密权限 `0600` 写入 `~/.yc-h3-engine/.env`，加 `--local` 写当前目录 `.env`，加 `--update` 更新已有键）：

```sh
python3 scripts/h3.py init
```

也可以参考 [.env.example](.env.example) 手动配置。切勿把真实 `.env` 或 `.yc-h3-engine/` 提交到 Git 仓库。更多配置优先级与沙盒无主目录方案见 [安装与配置说明](references/setup.md)。

### 第 2 步：环境与账户体检（只读）

```sh
# 本地环境与工作流配置检查
python3 scripts/h3.py doctor --json

# 可选：联网查询渠道余额与配额
python3 scripts/h3.py doctor --remote --provider chenyu --json
```

### 第 3 步：离线预检与报价（只读、零费用）

可以直接拿仓库自带的 [examples/t2v_shot.txt](examples/t2v_shot.txt) 试跑预检：

```sh
# 单镜预检
python3 scripts/h3.py preflight \
  --provider chenyu \
  --prompt-file examples/t2v_shot.txt \
  --out assets/clips/demo_t2v.mp4 \
  --json

# 批量清单预检（与 batch --file examples/batch.example.json --dry-run 等价）
python3 scripts/h3.py preflight --batch examples/batch.example.json --json
```

检查返回的通道、素材绑定（`prompt_bindings`）、输出帧数、警告（`warnings`）以及估价（`estimated_cny` / `estimated_points`）。

### 第 4 步：确认预算后执行生成

确认报价、范围与云端上传授权后，显式传入预算上限再执行（未定价配置需额外传 `--allow-unpriced`）：

```sh
# 单镜生成（晨羽，预算上限 0.4 元）
python3 scripts/h3.py gen \
  --provider chenyu \
  --prompt-file examples/t2v_shot.txt \
  --out assets/clips/demo_t2v.mp4 \
  --max-cny 0.4 \
  --json

# 批量并发生成（RunningHub，预算上限 100 积分，2 并发）
python3 scripts/h3.py batch \
  --file batch.json \
  --max-points 100 \
  --concurrency 2 \
  --json
```

### 第 5 步：断线恢复与查账

遇到断网、超时或中断时，**先查断点再续拉，切勿直接重跑新单**：

```sh
python3 scripts/h3.py jobs list --json
python3 scripts/h3.py jobs resume <task_key> --json
python3 scripts/h3.py jobs fetch <task_key> --out recovered.mp4 --json
python3 scripts/h3.py ledger summary --json
```

---

## 退出码约定

| 退出码 | 含义 |
|---|---|
| `0` | 执行成功（或预检通过且无警告） |
| `2` | 预检通过但有警告，或缺少预算确认 / `--allow-unpriced` 授权 |
| `3` | 阻断项（素材/格式错误、超预算停发、断点冲突或建单结果不明 `ambiguous`） |
| `1` | 参数错误或运行时异常 |

---

## 仓库结构

```text
yc-h3-engine/
├── SKILL.md                     # AI Agent 执行入口
├── .env.example                 # 环境变量配置模板
├── docs/images/                 # README 效果示例截图（不打入 Skill 发行包）
├── examples/                    # 最小离线提示词与批次清单样例
├── references/                  # 分场景参考文档（安装配置、双渠道手册、校验与清单）
├── scripts/
│   ├── h3.py                    # 唯一 CLI 入口
│   └── lib/                     # 引擎核心与工作流节点图
├── tools/pack_skillhub.py       # 发行包合规自检与白名单打包脚本
└── tests/test_engine.py         # 全离线单元测试（禁止真实付费请求）
```

---

## 离线测试与致谢

```sh
python3 -m unittest discover -s tests
python3 tools/pack_skillhub.py --check-only --no-overlay --json
```

- 原创代码与文档采用 [MIT License](LICENSE)。
- 感谢 [YZ金鱼公开工作流](https://www.runninghub.cn/post/2109907990638850050)，内置工作流节点图保留原作者署名，第三方许可说明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
