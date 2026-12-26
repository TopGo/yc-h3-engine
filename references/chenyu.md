# 晨羽按次工作流（`chenyu`）

## 1. 账号开通与余额检查

1. 登录 [晨羽](https://www.chenyu.cn)，在账户 API 管理中创建 API Key，确保具备「按次工作流调用」与「上传素材」权限。
2. 本 Skill 已内置固定的公开 5090 工作流与版本（`wf_f8b8f8ee12000cebc6bf`），**无需自行复制工作流**。
3. 按 [setup.md](setup.md) 写入 `CHENYU_API_KEY` 后，可联网检查余额：
   ```sh
   python3 "<skill_dir>/scripts/h3.py" doctor --provider chenyu --remote --json
   ```
4. **双钱包提醒**：晨羽分为现金 `balance` 和算力卡 `card_balance`。创作者费（每单 0.03 元）固定从**现金钱包**扣除；即使算力卡充足，现金低于 `0.03` 元时 `doctor` 也会给出 `balance_warning`。

## 2. 支持参数与素材上限

| 参数 / 限制 | 支持范围 | 说明 |
|---|---|---|
| `--workflow` | `jinyu-hybrid`（默认）/ `jinyu-combat` | 文戏默认；武打选 combat，并避开提示词中的 `bunny_crisp_motion`（可能出现兔耳） |
| `--seconds` | `1`–`15` 整数（默认 `5`） | 不支持小数秒数 |
| `--aspect` | `16:9`（默认）、`9:16`、`1:1`、`4:3`、`3:4`、`3:2`、`2:3`、`21:9` | 仅 `16:9` 且不开二倍放大有内置实测像素表，其余尺寸返回 `null` 并在验片时校验正偶数宽高与方向 |
| `--megapixels` | `0.2`–`2.0`（默认 `1.5`） | 控制输出像素规模 |
| 可选开关 | `--upscale-2x`、`--no-music`、`--save-last-frame` | 开启 `--upscale-2x` 属于未定价配置 |
| `--image` | 最多 **9 张** | 按传入顺序对应 `<Picture 1>`…`<Picture 9>`，单文件 ≤ 100 MB |
| `--audio` | 最多 **3 段** | 总时长 ≤ 15 秒，单文件 ≤ 100 MB |
| 参考视频与高级参数 | **不支持** | 参考视频、`--width`/`--height`、`--steps`、`--seed`、`--mystic-strength` 请改用 [RunningHub](runninghub.md) |

## 3. 计费估算与结算口径

- **可自动估价范围**：默认文戏（`jinyu-hybrid`）、`megapixels=1.5`、未开启 `--upscale-2x`。
  - 帧数按 24 fps 向上对齐至 `17k + 5`（例如 5 秒对应 124 帧）。
  - 估价公式：`(帧数 ÷ 24) × 26 × 0.12 ÷ 60 + 0.03` 元（5 秒约 `0.30` 元）。
- **未定价配置**：武打工作流、`megapixels != 1.5` 或开启 `--upscale-2x` 均标记为 `unpriced`，执行时必须获得用户明确授权并传入 `--allow-unpriced`。
- **实扣口径**：以晨羽结算状态 `settled` 的 `final_amount` 为准。成片就绪但尚未结算时，`gen` / `jobs resume` 最多额外等待 20 秒获取账单；若下载尚未完成（断点仍为 `submitted`），后续 `jobs fetch` 拿到结算值会自动回填流水；若已交付落盘（`delivered`）时仍未出账单，本地实扣保持未知（后续 `jobs fetch` 直接复用本地成片，不再重查远端），需以晨羽控制台账单为准。

## 4. 并发、断线恢复与限制

- 默认最多同时执行 **10 单**，在途断点上限 **60 单**，可通过 `YC_H3_CHENYU_MAX_CONCURRENCY` 与 `YC_H3_CHENYU_MAX_INFLIGHT` 调整。
- 单次轮询最长等待 3600 秒；超时或断网后运行 `jobs resume <task_key> --json` 续拉。
- **`ambiguous`（建单结果不明）恢复**：晨羽支持幂等键重放，`jobs resume <task_key>` 会使用原始 `idempotency_key` 与请求体重放（可能完成原先未受理的建单，沿用原授权）；若已在网页端查到订单号，也可直接 `jobs resume <task_key> --remote-task-id <run_order_id>`。
- **不支持取消**：晨羽按次 API 不提供取消订单接口，`jobs cancel` 会直接返回冲突提示。
- 批次清单示例见 [prompt-validation.md](prompt-validation.md)。
