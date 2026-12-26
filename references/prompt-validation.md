# 提示词校验、常见报错与批次清单

写提示词请搭配 [MiniMax 官方 `h3-prompt-writing`](https://github.com/MiniMax-AI/MiniMax-H3/tree/main/.agents/skills/h3-prompt-writing)。本文件说明本执行引擎的离线校验口径、常见报错排查和 `batch.json` 规范。

## 1. 提示词结构校验口径

- 必须为 **UTF-8 纯文本**，去掉 Markdown 代码围栏（```` ``` ````）。
- 每个段名独占行首、使用**英文冒号**（`:`），正文不可为空，首段前不得有额外说明文字。
- **有素材（`r2v` / `ref2va`）** 依次核对 6 段：
  1. `subject_definitions:`
  2. `summary:`
  3. `retention_analysis:`（不得出现说话人编号如 `(S1)`）
  4. `detailed_description:`
  5. `overall_soundscape:`
  6. `non_diegetic_music:`
- **无素材（`t2v` / `t2va`）** 依次核对 3 段：
  1. `integrated_multimodal_description:`
  2. `overall_soundscape:`
  3. `non_diegetic_music:`
- **镜头时间切点**：正文中 `[Shot 1]` 不带时间戳；后续镜头按序编号并附带严格递增且小于请求秒数的时间戳，例如 `[Shot 2] At 00:01.500,`。
- **输出帧数**：按 24 fps 向上对齐至 `17k + 5`（例如 5 秒为 124 帧）。
- **素材编号**：`<Picture N>`、`<Video N>`、`<Audio N>` 均从 `1` 开始编号，对照 `preflight` 返回的 `prompt_bindings` 核实文件与视频伴音槽位。单图同样走 `r2v`。

## 2. 常见阻断与警告速查

| 现象 | 类型 | 处理方式 |
|---|---|---|
| 缺少必须段名 / 段序错乱 / `ref2va` 首段前有多余文字 | 阻断（退出码 3） | 补齐对应 `ref2va` 或 `t2va` 段名，删除代码围栏和前置文字（`t2va` 首段前多余文字为退出码 2 警告） |
| `[Shot 2]` 缺时间戳或时间 `>= seconds` | 阻断（退出码 3） | 修正时间切点，确保严格递增且小于目标秒数 |
| `--no-music` 与已有配乐描述冲突 | 阻断（退出码 3） | 删掉配乐描述改为 `N/A`，或去掉 `--no-music`（缺配乐段时 `--no-music` 会自动补 `N/A`） |
| 扩展名与实际流不符 / 文件损坏 / 音频超 15 秒 | 阻断（退出码 3） | 检查实际媒体编码和时长，勿仅改文件后缀 |
| `non_diegetic_music` 非 `N/A` / 疑似负向词 / CJK 烧字幕风险 / 传图未在正文引用 / `bunny_crisp_motion` | 警告（退出码 2） | 逐项向用户说明风险，确认是否修改提示词或接受风险继续 |

## 3. 推荐项目目录布局

引擎只按显式路径读取素材，不强制目录结构。已有项目直接沿用原目录，无需搬动文件；从零新建项目或整理多镜批次时，推荐使用以下布局：

```text
<project>/
├── batch.json          # 批次清单（清单内相对路径以此文件所在目录为基准）
├── prompts/            # V01.txt, V02.txt ...
└── assets/
    ├── images/         # 角色/场景/关键帧参考图
    ├── audio/          # 参考音频或配音
    ├── videos/         # 参考视频（RunningHub）
    └── clips/          # 输出成片 mp4 与 *_last.png
```

- 单镜执行若用户未指定输出路径，默认传入 `--out assets/clips/<名称>.mp4`，并确保 `preflight` 与 `gen` 使用完全相同的 `--out`。
- `out` 的绝对路径参与断点键与请求摘要计算，批次开始后请固定项目目录位置；若中途移动了整个文件夹，先用 `jobs list` 找到原 `task_key`，再用 `jobs resume <task_key> --out <新路径>` 或 `jobs fetch <task_key> --out <新路径>` 取回已有订单，勿直接重跑批次。

## 4. `batch.json` 清单格式与示例

```json
{
  "provider": "runninghub",
  "tag": "demo",
  "defaults": {
    "seconds": 5,
    "aspect": "16:9",
    "mystic_strength": 0.35,
    "no_music": true
  },
  "items": [
    {
      "id": "V01",
      "prompt_file": "prompts/V01.txt",
      "out": "assets/clips/V01.mp4"
    },
    {
      "id": "V02",
      "images": ["assets/images/cast.png"],
      "audios": ["assets/audio/voice.wav"],
      "prompt_file": "prompts/V02.txt",
      "out": "assets/clips/V02.mp4",
      "save_last_frame": true
    }
  ]
}
```

规则要点：
- 顶层可以是含 `items` 的对象，也可以直接是 `items` 数组；所有相对路径均从 `batch.json` 所在目录算起。
- 每条记录提供 `prompt` 或 `prompt_file`（二选一），`out` 必填。
- 单镜 CLI 参数去掉 `--` 并将连字符改下划线即可写入清单（如 `--mystic-strength` → `mystic_strength`）；参考文件用 `images`、`audios`、`videos` 数组。
- `id` 省略时默认 `item_01` 起；断点默认按输出路径定位，也可用 `job_key` 指定唯一标识（批内不可重复）。命令行 `--provider` 与 `--tag` 优先于清单顶层值。
- `batch --file batch.json --dry-run --json` 与 `preflight --batch batch.json --json` 完全等价。任一镜头 `blocked` 会阻断整批；已交付项自动跳过复用且不占新单预算；`skipped_budget` 表示触发预算软顶停发。
