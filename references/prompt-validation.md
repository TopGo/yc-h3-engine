# 预检报错与清单

写词请安装 [MiniMax 官方 h3-prompt-writing](https://github.com/MiniMax-AI/MiniMax-H3/tree/main/.agents/skills/h3-prompt-writing)。此处只说明执行器校验口径。

- UTF-8 纯文本，去掉代码围栏。段名独占行首，使用英文冒号，正文不可为空。ref2va 依次核对 subject_definitions、summary、retention_analysis、detailed_description、overall_soundscape、non_diegetic_music。首段前不得有文字，retention_analysis 不得出现说话人编号 (Sx)。t2va 依次核对 integrated_multimodal_description、overall_soundscape、non_diegetic_music。
- 正文中 [Shot 1] 不带时间戳。后续按序编号，如 `[Shot 2] At 00:01.500,`，切点须严格递增且小于请求秒数。输出帧数按 24fps 对齐至 17k+5，5 秒为 124 帧。
- `<Picture N>`、`<Video N>`、`<Audio N>` 从 1 编号，对照 prompt_bindings 核实文件与伴音。单图用 r2v。检查实际媒体流和时长，不要仅修改扩展名。
- `--no-music` 在缺少配乐段时补 N/A，已有其他配乐描述会阻断。非 N/A、正文疑似负向词、CJK 烧字幕风险、传图未引用均需复核。武打避开 bunny_crisp_motion。

## batch.json 示例

```json
{
  "provider": "runninghub",
  "tag": "demo",
  "defaults": {"seconds": 5, "aspect": "16:9", "mystic_strength": 0.35, "no_music": true},
  "items": [
    {"id": "intro", "prompt_file": "intro.txt", "out": "clips/intro.mp4"},
    {"id": "talk", "images": ["cast.png"], "audios": ["voice.wav"], "prompt_file": "talk.txt", "out": "clips/talk.mp4", "save_last_frame": true}
  ]
}
```

也可直接用 items 数组。所有相对路径从清单所在目录算起。每条提供 prompt 或 prompt_file，out 必填。单镜参数去掉前缀并将连字符改为下划线，如 `--mystic-strength` 对应 mystic_strength。参考文件用 images、audios、videos 数组。省略 id 默认 item_01 起。默认按输出路径定位断点，job_key 可指定独立标识，同一批请勿重复。命令行 provider 和 tag 优先于顶层值。

`batch --file batch.json --dry-run --json` 与 `preflight --batch batch.json --json` 等价。缺文件、结构错误等 blocked 项会阻断整批。按币种核对估价，恢复和复用不预留新单费用。skipped_budget 表示预算停发。修复问题后核对断点，原请求直接续跑，已失败项需单独处理。
