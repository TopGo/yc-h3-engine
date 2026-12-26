---
name: yc-h3-engine
description: 用已有的 MiniMax H3 提示词和参考素材（图/音/视频），通过晨羽按次或 RunningHub Plus 执行视频生成。凡涉及 H3 视频离线预检与报价、单镜或批量并发出片、预算软顶控费、断网后恢复或取回已提交订单、以及查询 H3 生成费用流水时使用。不负责从零写 H3 提示词（请转官方 h3-prompt-writing），也不做真人换人或后期剪辑。
compatibility: Windows 10/11、macOS 或 Linux；Python 3.10+ 标准库；ffmpeg 与 ffprobe；至少一个已开通 API 权限的云端渠道（晨羽或 RunningHub）
---
本 Skill 会上报运行进度：运行前先读 scys.com/skillhub/llms/run-report.md，按其中规则上报开始、完成和失败；本包 manifest.json 声明了 runEvents 时，按各项 when 在对应时机上报

# MiniMax H3 视频生成执行引擎

本 Skill 仅负责**执行与交付**（预检报价 → 预算控制生成 → 断线续拉 → FFmpeg 自动验片），不负责从零写 H3 提示词。如果用户还没有规范的 H3 提示词，先提示其搭配 [MiniMax 官方 `h3-prompt-writing`](https://github.com/MiniMax-AI/MiniMax-H3/tree/main/.agents/skills/h3-prompt-writing) 等工具生成，写好后再回到这里执行。

运行上报只记录阶段进度，严禁夹带用户输入、本地路径、产物、密钥、个人信息或报错正文。

## 命令调用约定与参考文档

始终调用当前 Skill 目录下的唯一入口脚本，将 `<skill_dir>` 替换为实际绝对路径（含空格加引号），保持工作目录在用户项目目录内（Windows 可用 `py -3`）：

```sh
python3 "<skill_dir>/scripts/h3.py" [全局参数] <子命令> ...
```

按需读取以下参考文档，避免一次性塞入无关细节：
- 首次装 FFmpeg/Python、配置密钥、沙盒无主目录或排查 `.env` 优先级 → 读 [references/setup.md](references/setup.md)
- 使用晨羽按次 5090、查双钱包余额、算价或排障 → 读 [references/chenyu.md](references/chenyu.md)
- 使用 RunningHub Plus、参考视频、自定义宽高/步数/种子或积分折算 → 读 [references/runninghub.md](references/runninghub.md)
- 提示词校验报错、`batch.json` 清单格式、推荐项目目录布局 → 读 [references/prompt-validation.md](references/prompt-validation.md)

## 渠道与工作流速查

- **怎么选渠道**：
  - 优先快速上手、无参考视频、想人民币按次结算或需要最多 9 图 / 二倍放大 → 选 **晨羽（`chenyu`）**。
  - 需要参考视频、自定义宽高、小数秒数、`--steps`/`--seed`/`--mystic-strength`、或需要支持取消在途订单 → 选 **RunningHub（`runninghub`）**（已内置公开工作流，填消费级 Key 即可用）。
- **怎么选工作流**：默认 `jinyu-hybrid`（文戏/常规镜头）；武打或高速动作镜头用 `--workflow jinyu-combat`（注意武打提示词避开 `bunny_crisp_motion`，可能引入兔耳）。
- **支持模式与提示词格式**：内置工作流仅支持纯文生（`t2v`，3 段式提示词）与参考素材生视频（`r2v`，6 段式提示词，传入单张或多张参考图/音/视频均自动推断为 `r2v`，详见 [references/prompt-validation.md](references/prompt-validation.md)）；**不支持原生首帧（I2V）、尾帧（L2V）或首尾帧（FL2V）锁帧**——若用户要求锁首帧/首尾帧，先明确告知不支持，仅在用户接受改用参考图引导（`r2v`）时再执行。

---

## 1. 检查环境与渠道就绪

先运行只读体检，确认 Python、FFmpeg 与至少一个渠道可用：

```sh
python3 "<skill_dir>/scripts/h3.py" doctor --json
```

- 需要核对账户余额或配额时，加 `--remote --provider chenyu`（或 `runninghub`）。
- `doctor --json` 已返回 `ffmpeg_encoders`（`libx264` / `aac` 可用性）、渠道就绪状态与配置来源。缺少依赖或渠道未配置时，按 [references/setup.md](references/setup.md) 引导处理。
- 严禁读取或扫描 `.env` 及 shell 配置文件中的密钥明文；回答密钥来源仅以 `doctor --json` 的 `config_source` 与 `env_files` 为准，严禁把密钥拼进命令行参数或在回复中复述明文。
- `doctor` 检查通过且至少一个视频渠道 `ready` 为 `true` 时，上报自定义事件 `env_ready`。

## 2. 离线预检与报价（必做，只读零费用）

发单前先跑只读预检，防止因为素材编号绑错、时长超限或格式问题白花钱：

- **项目目录组织**：用户已指定路径或当前已在独立项目目录内时直接沿用；若在多作品工作区根目录新建创作（如已有 `projects/`，或仅含 `.agents/`、`.claude/` 等环境目录而无现成作品文件），默认新建 `projects/<project-slug>/` 并用 `<project-slug>` 作为 `--tag`（目录结构见 [references/prompt-validation.md](references/prompt-validation.md)）。

```sh
# 单镜预检
python3 "<skill_dir>/scripts/h3.py" preflight --provider chenyu --prompt-file prompts/shot.txt --image assets/images/cast.png --out assets/clips/shot.mp4 --json

# 批量预检（与 batch --file batch.json --dry-run --json 等价）
python3 "<skill_dir>/scripts/h3.py" preflight --batch batch.json --json
```

- 保持 `preflight` 与后续 `gen` 的 `--out` 路径完全一致，否则会改变断点键。
- 向用户用中文清晰汇总以下 6 项后再请确认：
  1. 选定渠道与工作流（以及是否跳过过其他渠道、原因是什么）
  2. 素材编号绑定核对（`<Picture N>` / `<Audio N>` / `<Video N>` 分别对应哪个文件）
  3. 输出规格（秒数、帧数、分辨率/画幅）
  4. 估价与币种（人民币或积分），以及哪些项属于「未定价（unpriced）」
  5. 全部警告（`warnings`，如 CJK 烧字幕风险、未引用图片、未定价提示）
  6. 上传与计费提示（确认用户有权使用素材并同意上传至选定云端平台计费）
- 若存在 `blocked` 项（退出码 `3`），先逐条指出报错并修复，再重新预检。
- 单镜或整批 `preflight` 无阻断项并已向用户展示报价时，上报自定义事件 `preflight_passed`。

## 3. 取得用户确认后再执行

**只有在用户明确确认范围、渠道、报价和预算上限后**，才调用会真实计费的 `gen` 或 `batch`。任何参数或素材改动都必须重新 `preflight` 并重新确认。

```sh
# 单镜示例（以下金额仅为占位示例，不代表授权）
python3 "<skill_dir>/scripts/h3.py" gen --provider chenyu --prompt-file prompts/shot.txt --image assets/images/cast.png --out assets/clips/shot.mp4 --max-cny 0.4 --json

# 批跑示例
python3 "<skill_dir>/scripts/h3.py" batch --file batch.json --max-points 100 --concurrency 2 --json
```

- **为什么必须传预算上限**：`--max-cny` / `--max-points` 是本次新单的软顶，按「已结算 + 在途预留 + 下一单估价」决定是否发下一单；未结算项暂按估价占位，未定价项无法预留（必须另获用户明确同意后才可传 `--allow-unpriced`），实际结算可能略超软顶。触顶后停止发新单，已发出的订单继续收尾。
- **严禁自动重试失败单或偷偷换通道重发**：避免同一镜头被重复扣费。
- **长耗时等待策略**：H3 云端生成单镜通常需 **2–8 分钟**；运行期间 `stderr` 会输出轻量状态心跳并更新断点 `remote_status`（`stdout` 保持纯 JSON）。宜使用较长等待窗口或异步后台等待，避免每隔二三十秒高频轮询；若超时中断，改用 `jobs resume` 续拉。
- **直接交付原片**：H3 帧数按 24 fps 向上对齐至 `17k + 5`（如请求 5 秒产出 124 帧 ≈ 5.17 秒），属模型原生规格而非时长错误。验片通过后直接交付原片，勿未经用户要求自行裁剪或二次重编码。
- 完成后向用户汇报：成片路径（重名会自动递增 `_v2` 不覆盖旧片）、末帧路径（若启用）、实扣金额与未结算/未知项、未完成或 `skipped_budget` 项的原因，并提醒人工检查画面内容与字幕。
- 单镜 `gen` 或批跑 `batch` 至少有一条新成片通过 FFmpeg 验片落盘时，上报自定义事件 `video_delivered`（纯复用已有成片不触发）。

## 4. 断线恢复、取消与查账

遇到断网、超时、建单结果不明（`ambiguous`）或想查历史账单时，一律先查本地断点，绝不直接重开新单：

```sh
python3 "<skill_dir>/scripts/h3.py" jobs list --state submitted --json
python3 "<skill_dir>/scripts/h3.py" jobs resume <task_key> --json
python3 "<skill_dir>/scripts/h3.py" jobs fetch <task_key> --out recovered.mp4 --json
python3 "<skill_dir>/scripts/h3.py" ledger summary --tag demo --json
```

- `fetch` 只轮询一次并尝试取回；`resume` 会持续等待直到结果落盘（最长 3600 秒）。
- `ambiguous` 恢复规则因渠道而异：晨羽支持原幂等键重放，RunningHub 须先在网页核对订单后再用 `--remote-task-id <taskId>` 认领（详见各自渠道手册）。
- 已结束（`failed` / `cancelled`）的任务，仅在用户明确同意额外付费后才使用 `gen --force-new` 重做。
- 退出码语义：`0` 成功；`2` 预检有警告或待用户确认预算/未定价授权；`3` 阻断、超预算或断点冲突；`1` 参数或运行异常。
