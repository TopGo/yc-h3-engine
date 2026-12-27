# 安装、密钥配置与环境优先级

本文件供首次装环境、配置或更换 API Key、以及在受限沙盒环境中运行时查阅。

## 1. 基础运行依赖

仅需 **Python 3.10+ 标准库** 与 **FFmpeg / FFprobe**（需支持 `libx264` 和 `AAC`），不依赖任何第三方 Python 包。

- 校验环境：`python3 "<skill_dir>/scripts/h3.py" doctor --json`（Windows 可用 `py -3`）。返回结果已包含 `ffmpeg_encoders`（`libx264` 与 `aac`）可用性检查。
- 若 `doctor` 提示缺少 `ffmpeg` 或 `ffprobe`：先征得用户同意再由 Agent 协助安装：
  - macOS：`brew install ffmpeg`
  - Windows：`winget install -e --id Gyan.FFmpeg --accept-source-agreements --accept-package-agreements`（装完刷新当前会话 `PATH` 或重启终端后再跑 `doctor`）
  - 安装失败或缺少 Python 3.10+ 时，引导用户从 [Python 官网](https://www.python.org/downloads/) 与 [FFmpeg 官网](https://ffmpeg.org/download.html) 下载并加入 `PATH`。
- 所需本地权限：读取参考素材文件、写入输出成片目录、读写本地数据目录（默认 `~/.yc-h3-engine`）。
- 所需云端权限：至少一个已开通 API 权限且有余额的账号（[晨羽](chenyu.md) 或 [RunningHub](runninghub.md)）。提交任务会上传提示词和参考素材到所选平台并产生计费，执行前须确认用户授权。

## 2. 配置密钥（两种方式）

### 方式 A：用户在本地终端运行 `init`（首选，密钥不经过聊天记录）

```sh
# 交互式写入全局默认配置 ~/.yc-h3-engine/.env（输入密钥不回显）
python3 "<skill_dir>/scripts/h3.py" init

# 更新已有键
python3 "<skill_dir>/scripts/h3.py" init --update

# 改为写入当前项目目录 ./.env
python3 "<skill_dir>/scripts/h3.py" init --local --update
```

自动化脚本也可通过安全标准输入传 JSON：`python3 "<skill_dir>/scripts/h3.py" init --from-stdin-json --update`。

### 方式 B：用户把密钥发给 Agent 代写入（可选便捷方式）

如果用户选择在对话中直接提供密钥，Agent **必须严格按以下安全步骤处理**：

1. 仅把用户**本次新提供的键值**写成 UTF-8 JSON 文件，存放到**系统临时目录**（严禁放到项目目录或仓库内）。
2. 调用：
   ```sh
   python3 "<skill_dir>/scripts/h3.py" init --from-json-file "<临时JSON路径>" --update
   ```
   （按需加 `--local` 或全局 `--env-file`；所有全局参数必须放在子命令 `init` 之前。）
3. **无论命令成功还是失败，立即删除该临时 JSON 文件。**
4. 写入完成后运行 `doctor --json`（需要核对余额时加 `--remote`）验证。
5. **安全红线**：严禁读取或扫描 `.env`、`~/.zshrc`、`~/.bashrc`、`~/.zprofile` 等可能包含密钥的文件（回答密钥来源仅以 `doctor --json` 的 `config_source` 与 `env_files` 为准）、严禁把密钥拼进命令行参数、严禁打印 `.env` 内容或在回复中复述明文；并提醒用户聊天记录留痕，必要时可随时到对应平台轮换密钥。

## 3. 环境变量与优先级

配置按「逐键覆盖」生效，优先级从高到低：

| 优先级 | 来源 | 说明 |
|---|---|---|
| 1（最高） | 全局参数 `--env-file <路径>` | 显式指定配置文件（放在子命令之前；须为当前工作目录内 `.env` / `*.env` 相对路径，禁 `~`、绝对路径、`..` 与符号链接） |
| 2 | 当前工作目录 `./.env` | 项目级独立配置 |
| 3 | 用户主目录 `~/.yc-h3-engine/.env` | 全局默认配置（文件权限 `0600`） |
| 4 | 进程环境变量 | Shell 导出的环境变量 |
| 5（最低） | 兼容工作区只读回退 | 仅当当前目录或上层存在 `workbench-env.json` 或显式设置 `CRW_DATA_DIR` 时，只读复用其中的 `runninghub_key_file`（不复制到 `.env`，`doctor --json` 会显示 `config_source: "workbench"`） |

支持的配置项如下（GitHub 开源仓库另附 `.env.example` 模板）：
- `CHENYU_API_KEY`：晨羽 API Key
- `RUNNINGHUB_API_KEY`：RunningHub 消费级-会员 API Key
- `RUNNINGHUB_CNY_PER_POINT`：可选，RunningHub 单积分折合人民币汇率，配后自动输出人民币估价与实扣
- `YC_H3_PROVIDER_ORDER`：默认渠道顺位，默认 `chenyu,runninghub`
- `YC_H3_DATA_DIR`：断点与流水数据目录，默认 `~/.yc-h3-engine`（显式配置 `--data-dir` 或 `YC_H3_DATA_DIR` 时须为受控目录内相对路径，禁 `~`、绝对路径、`..` 与符号链接）
- `YC_H3_CHENYU_MAX_CONCURRENCY` / `YC_H3_CHENYU_MAX_INFLIGHT`：晨羽并发与在途上限（默认 `10` / `60`）
- `YC_H3_RUNNINGHUB_MAX_CONCURRENCY`：RunningHub 并发上限（默认 `3`）

## 4. 受限沙盒（无权访问用户主目录）兜底

若当前运行环境无权读写 `~/.yc-h3-engine`：
- 改用 `init --local --from-json-file "<临时JSON>" --update`，并在 JSON 中一并写入 `"YC_H3_DATA_DIR": ".yc-h3-engine"`。
- 写在 `.env` 中的相对 `YC_H3_DATA_DIR` 会按该 `.env` 所在目录解析，断点恢复时继续沿用同一配置即可。
- 提醒用户**不要**将项目内的 `.env` 和 `.yc-h3-engine/` 提交到版本库。
