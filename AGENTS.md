# yc-h3-engine

- 单人跨平台纯 Skill。根目录 SKILL.md 描述主流程，SkillHub 专属 manifest.json、运行上报引导与附加文档放在本地 .skillhub-overlay/。唯一入口 python3 scripts/h3.py，运行依赖仅 Python 3.10+ 标准库和 ffmpeg、ffprobe。Windows 与 POSIX 文件锁集中在 scripts/lib/fsutil.py。
- 仅支持晨羽按次与 RunningHub Plus，逻辑工作流 jinyu-hybrid 和 jinyu-combat。节点图保留 YZ金鱼署名。勿打包密钥、个人工作流 ID、.env、运行数据或模型权重。
- doctor、preflight 和批次 dry-run 只读。真实提交前须获用户授权，检查币种预算及未定价放行、素材 SHA-256 和原单断点。禁止自动重提交失败任务或换通道重试。排查先用 jobs。成片通过双流解码和规格检查后原子不覆盖发布。
- 不在输出、错误、日志、流水和断点中记录密钥。发布前运行 python3 -m unittest discover -s tests；开源仓自检运行 python3 tools/pack_skillhub.py --check-only --no-overlay --json，SkillHub 打包发布（需本地 .skillhub-overlay/）运行 python3 tools/pack_skillhub.py --json。测试仅离线，禁止调用真实付费接口。未经授权不提交、不推送、不上传。
