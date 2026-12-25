# YC · MiniMax H3 视频生成

给已有 H3 提示词的短片创作者使用。把整个目录作为一个 Skill 安装，入口为 [SKILL.md](SKILL.md)。也可以直接从仓库根目录运行。脚本只需 Python 3.10+ 标准库、ffmpeg 和 ffprobe，支持 Windows 10/11、macOS 与 Linux。Windows 可把 python3 换成 py -3。

## 开始使用

从 [Python](https://www.python.org/downloads/) 和 [FFmpeg](https://ffmpeg.org/download.html) 安装工具并加入 PATH（macOS 可用 `brew install ffmpeg`，Windows 可用 `winget install -e --id Gyan.FFmpeg --accept-source-agreements --accept-package-agreements` 后重启终端）。在[晨羽](references/chenyu.md)或 [RunningHub](references/runninghub.md) 开通 API 权限。后者还需保存自己的工作流副本。安装为 Skill 后可直接把密钥发给 Agent 代写入，也可在本机私密终端运行 `init` 配置（已有键加 `--update` 更新，默认写入 `~/.yc-h3-engine/.env`，`--local` 写当前目录）。若环境无权访问用户主目录，改用项目内 `./.env` 并在其中写 `YC_H3_DATA_DIR=.yc-h3-engine`（相对该 `.env` 所在目录解析）。不要提交配置文件与本地运行目录。

```sh
python3 scripts/h3.py init
python3 scripts/h3.py doctor --json
python3 scripts/h3.py preflight --provider chenyu --prompt-file prompts/shot.txt --out assets/clips/shot.mp4 --json
```

先看通道、绑定、警告和报价。确认同意向选定服务上传素材和提示词并付费后再执行。示例只适用于已确认预算的默认文戏。

```sh
python3 scripts/h3.py gen --provider chenyu --prompt-file prompts/shot.txt --out assets/clips/shot.mp4 --max-cny 0.4
python3 scripts/h3.py jobs list
python3 scripts/h3.py ledger summary
```

[按推荐布局与示例准备清单](references/prompt-validation.md)，运行 `python3 scripts/h3.py preflight --batch batch.json`，确认后用 `python3 scripts/h3.py batch --file batch.json --max-points 100 --concurrency 2` 跑 RunningHub 清单。未定价镜头需要单独授权 --allow-unpriced。软顶按本次新单估算控制发单，实际结算可能更高，未知费用不计入实扣合计。断线后先用 `jobs resume <task_key>`，不要直接重开订单。自动检查帧率、帧数、尺寸、双声道和解码，内容与字幕仍需人工检查。

提示词创作请使用 [MiniMax 官方 h3-prompt-writing](https://github.com/MiniMax-AI/MiniMax-H3/tree/main/.agents/skills/h3-prompt-writing)。原创部分采用 MIT，感谢 [YZ金鱼公开工作流](https://www.runninghub.cn/post/2109907990638850050)，节点图许可见[第三方说明](THIRD_PARTY_NOTICES.md)。离线测试运行 `python3 -m unittest discover -s tests`，打包运行 `python3 tools/pack_skillhub.py --json`。
