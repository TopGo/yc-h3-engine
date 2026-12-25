# RunningHub Plus 48GB

登录 [RunningHub](https://www.runninghub.cn)，在 API 管理中开通消费级 API Key，确认有工作流调用、上传、查询与取消权限。打开 [YZ金鱼公开工作流](https://www.runninghub.cn/post/2109907990638850050)，保存到自己的工作流，进入自己的副本，从工作流详情或副本页面地址复制纯数字工作流 ID。不要使用帖子编号。可将 RUNNINGHUB_API_KEY 与副本工作流 ID 直接发给 Agent 代写入（或在私密终端运行 `init --update`）。分开管理副本时在 .env 写 RUNNINGHUB_WORKFLOW_ID_HYBRID、RUNNINGHUB_WORKFLOW_ID_COMBAT，优先于通用值。

- `doctor --provider runninghub --remote --json` 查询 remainPoint、remainCoins 和 currentTaskCounts。默认 3 并发，可用 YC_H3_RUNNINGHUB_MAX_CONCURRENCY 调整。
- `--seconds` 支持 0.2–15 秒，默认 5。默认 16:9 为 1664×928，9:16 为 928×1664，1:1 为 1248×1248。也可不用画幅，成对给 `--width`、`--height`，均为 32 的正倍数，最长边 1664，总像素至多 1,572,864。
- `--steps` 7–100，默认 12。`--seed` 默认 -1 随机，或用无符号 64 位整数。`--mystic-strength` 0–1，默认 0.35，对应节点 400 的 strength_model。可加 `--no-music`、`--save-last-frame`。武打提示词避开 bunny_crisp_motion，可能引入兔耳。
- 最多 6 图、3 音频、1 视频。音频和视频分别累计不超过 15 秒。视频伴音占用第一个音频槽，独立音频从第二个开始。`--mute-reference-video` 可去伴音。提交前在临时目录规范化为 24fps CFR，宽高向下 32 对齐，帧数在原片和目标帧数较小值内向下取 17k+5，至少 5 帧，伴音同步裁切，转换后不得超过 30 MB。
- 无参考视频、12 步、预设尺寸按 round(秒数 × 37) × 0.23 估积分，保留一位小数。可按自己的兑换成本配置 RUNNINGHUB_CNY_PER_POINT。其他配置未定价。实扣优先 chargedPoint，兼容 consumePoint、consumePoints。
- 未确认建单时先在网页核对账户、任务和时间，确认后用 `jobs resume <task_key> --remote-task-id <taskId>` 认领。已提交可用 `jobs cancel <task_key> --reason "用户取消"`，取消不保证退款。批次见[清单示例](prompt-validation.md)。
