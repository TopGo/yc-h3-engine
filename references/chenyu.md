# 晨羽按次工作流

登录 [晨羽](https://www.chenyu.cn)，在账户 API 管理中创建 Key，确保有调用按次工作流和上传素材的权限。可将 CHENYU_API_KEY 直接发给 Agent 代写入（或在私密终端运行 `python3 <skill_dir>/scripts/h3.py init --update`）。已固定公开 5090 工作流与版本，无需复制。用 `doctor --provider chenyu --remote --json` 查现金 balance 和算力卡 card_balance。创作者费走现金，现金低于 0.03 元会提醒，算力卡余额充足仍应核对现金。

- `--provider chenyu`，`--seconds` 整数 1–15，默认 5。默认画幅 16:9，也支持 9:16、1:1、4:3、3:4、3:2、2:3、21:9。`--megapixels` 取 0.2–2.0，默认 1.5。可用 `--upscale-2x`、`--no-music` 和 `--save-last-frame`。精确尺寸仅在已有实测表时给出，其余返回 null，验片检查正偶数尺寸与方向。
- 按顺序重复 `--image` 至多 9 张、`--audio` 至多 3 段共 15 秒，每文件最多 100 MB。参考视频、自定义宽高、步数、种子和 Mystic 强度请用 RunningHub。
- 默认文戏 1.5 MP 且不开二倍放大，按 24 fps 将帧数向上对齐到 `17k+5`，再按输出时长（帧数 ÷ 24）× 26 × 0.12 ÷ 60 + 0.03 元估算。请求 5 秒对应 124 帧，约 0.30 元。其他配置未定价。武打不要写 bunny_crisp_motion，可能出现兔耳。
- 默认同时执行 10 单，在途断点上限 60。用 YC_H3_CHENYU_MAX_CONCURRENCY 和 YC_H3_CHENYU_MAX_INFLIGHT 调整。轮询最长 3600 秒，超时后用 `jobs resume <task_key>`。ambiguous 用原始幂等键和请求体重放，可能完成原先未受理的建单，须沿用原授权。若已知订单号也可加 `--remote-task-id <run_order_id>`。晨羽不支持 jobs cancel。
- 以 settled 的 final_amount 为实扣。未结算时实扣留空，汇总只加已知实扣。批次见[清单示例](prompt-validation.md)。
