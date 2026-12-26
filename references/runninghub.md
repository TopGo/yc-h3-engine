# RunningHub Plus 48GB（`runninghub`）

## 1. 开通 API Key（开箱即用，个人副本 ID 可选覆盖）

1. 登录 [RunningHub](https://www.runninghub.cn)，在控制台 API 管理中开通 **消费级-会员** API Key（直达入口：`https://www.runninghub.cn/call-api/bill-task?tab=keys&type=consumer`，**切勿误选「企业级-共享」Key**），确保具备「工作流调用、上传、查询与取消」权限且账户有可用付费积分/会员币。
2. 本 Skill 已内置 [YZ金鱼公开工作流](https://www.runninghub.cn/post/2109907990638850050) 的完整 API 节点图与默认公开 `workflow_id`（`2109907990638850050`），提交时会携带完整节点图 JSON，**通常只需配置 `RUNNINGHUB_API_KEY` 即可直接使用，无需手动复制副本**。
3. **可选覆盖**：如果你需要换成自己保存的工作流副本（或遇到平台策略变动需用个人副本），可在 RunningHub 将上述公开工作流保存到自己的工作流，复制个人副本的纯数字 ID，按 [setup.md](setup.md) 写入 `RUNNINGHUB_WORKFLOW_ID`（文戏和武打分开管理时可分别配置 `RUNNINGHUB_WORKFLOW_ID_HYBRID` 与 `RUNNINGHUB_WORKFLOW_ID_COMBAT`，优先级高于通用值）。
4. 联网检查配额与任务数：
   ```sh
   python3 "<skill_dir>/scripts/h3.py" doctor --provider runninghub --remote --json
   ```
   会返回 `remainPoint`、`remainCoins`、`currentTaskCounts` 以及 `workflow_id_source`（`public_default` 或 `override`）等字段。

## 2. 支持参数与素材规范

| 参数 / 限制 | 支持范围 | 说明 |
|---|---|---|
| `--workflow` | `jinyu-hybrid`（默认）/ `jinyu-combat` | 节点图内置校验；武打提示词避开 `bunny_crisp_motion`（可能引入兔耳） |
| `--seconds` | `0.2`–`15.0`（默认 `5`） | 支持小数秒数 |
| `--aspect` / 宽高 | 预设 `16:9`（1664×928）、`9:16`（928×1664）、`1:1`（1248×1248） | 也可不传 `--aspect`，成对传入 `--width` 与 `--height`（须为 32 正倍数、最长边 ≤ 1664、总像素 ≤ 1,572,864） |
| `--steps` | `7`–`100`（默认 `12`） | 需严格大于节点图中的 `transition_step` |
| `--seed` | `-1`（随机，默认）或无符号 64 位整数 | 固定种子可用于复现 |
| `--mystic-strength` | `0`–`1`（默认 `0.35`） | 对应节点 400 的 `strength_model` |
| 可选开关 | `--no-music`、`--save-last-frame`、`--mute-reference-video` | 不支持晨羽专属的 `--megapixels` 与 `--upscale-2x` |
| 素材上限 | 最多 **6 图、3 音频、1 视频** | 音频累计 ≤ 15 秒，视频 ≤ 15 秒 |

**参考视频与伴音槽位规则**：
- 若传入参考视频且未开 `--mute-reference-video`，**视频伴音自动占用 `<Audio 1>`**，独立传入的音频依次从 `<Audio 2>` 开始编号（预检输出的 `prompt_bindings` 会明确展示）。
- 上传前会在系统临时目录自动把参考视频规范化为 **24 fps CFR**、宽高向下 32 对齐、帧数在原片与目标帧数较小值内向下取 `17k + 5`（至少 5 帧）并同步裁切伴音；规范化后超过 30 MB 会阻断。

## 3. 积分估算、人民币折算与实扣

- **可自动估价范围**：无参考视频、`steps=12`、使用预设画幅（未自定义 `--width`/`--height`）。
  - 估价公式：`round(seconds × 37) × 0.23` 积分（保留 1 位小数，5 秒约 `42.6` 积分）。
- **人民币折算**：在 `.env` 配置 `RUNNINGHUB_CNY_PER_POINT`（例如按自己的充值/会员兑换成本计算单积分人民币价格），引擎会自动同步计算 `estimated_cny` 和 `actual_cny`，方便统一对账和预算控制。
- **未定价配置**：含参考视频、自定义宽高或非 12 步均标记为 `unpriced`，需用户明确授权并传 `--allow-unpriced`。
- **实扣口径**：优先读取 `chargedPoint`，兼容 `consumePoint` / `consumePoints`。

## 4. 并发、断线认领与取消

- 默认最多同时执行 **3 单**，可用 `YC_H3_RUNNINGHUB_MAX_CONCURRENCY` 调整。
- **`ambiguous`（建单结果不明）恢复**：RunningHub 不支持自动幂等重放，**严禁直接重跑新单**。请先在 RunningHub 网页任务列表中按账号、工作流和时间核对是否已建单；确认已建单后，复制远端 `taskId` 并执行认领：
  ```sh
  python3 "<skill_dir>/scripts/h3.py" jobs resume <task_key> --remote-task-id <taskId> --json
  ```
- **取消已提交任务**：
  ```sh
  python3 "<skill_dir>/scripts/h3.py" jobs cancel <task_key> --reason "用户取消" --json
  ```
  注意：取消请求不保证平台退还已消耗积分。
- 批次清单示例见 [prompt-validation.md](prompt-validation.md)。
