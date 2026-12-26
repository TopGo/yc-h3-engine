"""Run MiniMax H3 directly from an installed Skill directory."""
import argparse
import json
import sys

sys.dont_write_bytecode = True
if sys.version_info < (3, 10):
    sys.exit("需要 Python 3.10 或更高版本")

from lib import batch, config, ledger, tasks, runninghub, video_common as video
from lib.fsutil import redact_data


class Parser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, allow_abbrev=False, **kwargs)

    def error(self, message):
        # Never repeat unknown arguments (a mistakenly pasted credential).
        raise ValueError("命令参数错误，请使用 --help 检查参数")


def parser():
    root = Parser(description="MiniMax H3 双通道视频生成。先 preflight 报价，再确认预算。")
    root.add_argument("--env-file")
    root.add_argument("--data-dir")
    commands = root.add_subparsers(dest="command", required=True)

    def command(group, name, provider=False):
        p = group.add_parser(name)
        p.add_argument("--json", action="store_true")
        if provider:
            p.add_argument("--provider", choices=config.PROVIDERS)
        return p

    init = command(commands, "init")
    for option in ("local", "update", "from-stdin-json"):
        init.add_argument("--" + option, action="store_true")
    init.add_argument("--from-json-file")
    doctor = command(commands, "doctor", True)
    doctor.add_argument("--remote", action="store_true")
    check = command(commands, "preflight", True)
    check.add_argument("--batch")
    gen = command(commands, "gen", True)
    gen.add_argument("--force-new", action="store_true")
    for p in (check, gen):
        for name in ("prompt", "prompt-file", "out", "job-key", "task", "workflow", "aspect"):
            p.add_argument("--" + name)
        for name in ("width", "height", "steps", "seed", "seconds", "megapixels", "mystic-strength"):
            p.add_argument("--" + name, type=float if name in ("seconds", "megapixels", "mystic-strength") else int)
        for name in sorted(batch.FLAGS):
            p.add_argument("--" + name.replace("_", "-"), action="store_true", default=None)
        for name in video.MEDIA_LISTS:
            p.add_argument("--" + name[:-1], dest=name, action="append")
    many = command(commands, "batch", True)
    many.add_argument("--file", required=True)
    many.add_argument("--dry-run", action="store_true")
    many.add_argument("--concurrency", type=int)
    for p in (gen, many):
        p.add_argument("--max-cny", type=float)
        p.add_argument("--max-points", type=float)
        p.add_argument("--allow-unpriced", action="store_true")
        p.add_argument("--tag")
    jobs = commands.add_parser("jobs").add_subparsers(dest="action", required=True)
    command(jobs, "list", True).add_argument("--state")
    for name in ("resume", "fetch", "cancel"):
        p = command(jobs, name)
        p.add_argument("task_key")
        p.add_argument("--reason" if name == "cancel" else "--out")
        if name == "resume":
            p.add_argument("--remote-task-id")
    book = commands.add_parser("ledger").add_subparsers(dest="action", required=True)
    summary = command(book, "summary", True)
    summary.add_argument("--tag")
    summary.add_argument("--since")
    return root


def doctor(cfg, args):
    order = config.provider_order(cfg)
    report = dict(python=sys.version.split()[0], ffmpeg=video.ffmpeg_bin(), ffprobe=video.ffprobe_bin(),
                  env_files=list(map(str, cfg.env_files)), data_dir=str(cfg.data_dir), provider_order=order,
                  workbench=dict(cfg.workbench), providers={})
    for name in [args.provider] if args.provider else config.PROVIDERS:
        module = tasks.PROVIDERS[name]
        item = report["providers"][name] = {"ready": False, "workflows": {}}
        try:
            item["max_concurrency"] = tasks.limit(cfg, name)
            if name == "chenyu":
                item["max_inflight"] = tasks.limit(cfg, name, "INFLIGHT")
            for workflow, spec in module.load_registry()["workflows"].items():
                details = dict(tasks=spec["tasks"], media_caps=module.workflow_media_caps(spec),
                               seconds=[spec["min_seconds"], spec["max_seconds"]])
                if module is runninghub:
                    module.load_and_verify_graph(spec)
                    details.update(instance_type=spec["instance_type"], sizes=spec["sizes"], mystic_strength=0.35)
                    try:
                        resolved_wid = runninghub.workflow_id(cfg, workflow, spec.get("workflow_id"))
                        details["configured"] = True
                        details["workflow_id_source"] = "public_default" if resolved_wid == spec.get("workflow_id") else "override"
                    except ValueError as exc:
                        details["configured"] = False
                        details["error"] = str(exc)
                else:
                    details.update(gpu_model=spec["gpu_model"], configured=True, aspects=list(spec["aspect_options"]))
                item["workflows"][workflow] = details
            key = config.api_key(cfg, name)
            source = cfg.key_source(name.upper() + "_API_KEY")
            if source:
                item["config_source"] = source
            if module is runninghub and cfg.get("RUNNINGHUB_CNY_PER_POINT"):
                rate = runninghub.http.number(cfg.get("RUNNINGHUB_CNY_PER_POINT"))
                if not rate:
                    raise ValueError("RUNNINGHUB_CNY_PER_POINT 须为有限正数")
                item["cny_per_point"] = rate
            if args.remote:
                item.update(module.account(key))
            if not any(w["configured"] for w in item["workflows"].values()):
                raise ValueError("未配置有效 RunningHub 工作流 ID")
            item["ready"] = True
        except (ValueError, KeyError, RuntimeError, OSError) as exc:
            item["error"] = str(exc)
    report["ready"] = bool(report["ffmpeg"] and report["ffprobe"] and
                           any(p["ready"] for p in report["providers"].values()))
    return report, int(args.remote and not report["ready"])


def dispatch(cfg, args):
    if args.command == "doctor":
        return doctor(cfg, args)
    if args.command == "ledger":
        return ledger.summary(cfg, args), 0
    if args.command == "jobs":
        if args.action == "list":
            return {"items": [tasks.public(r) for r in tasks.records(cfg) if
                              (not args.provider or r["provider"] == args.provider) and
                              (not args.state or r["state"] == args.state)]}, 0
        if args.action == "cancel":
            return tasks.cancel(cfg, args.task_key, args.reason), 0
        return tasks.execute(cfg, args.task_key, action=args.action, out=args.out,
                             remote=getattr(args, "remote_task_id", None)), 0
    options = {k: v for k, v in vars(args).items() if k in batch.OPTIONS and v is not None}
    if args.command == "batch" or getattr(args, "batch", None):
        if options:
            raise ValueError("批次不能混用单镜参数")
        path = args.file if args.command == "batch" else args.batch
        plans, tag = batch.load(cfg, path, args.provider)
        report = batch.preview(plans)
        if report["summary"]["blocked_count"]:
            return report, 3
        if args.command == "preflight" or args.dry_run:
            return report, 2 if any(q["warnings"] for q in report["items"]) else 0
        return batch.run(cfg, plans, args, args.tag or tag)
    if args.command == "gen" and args.max_cny is None and args.max_points is None and not args.allow_unpriced:
        raise batch.Confirmation("先看 preflight 报价，再传预算上限 --max-cny 或 --max-points")
    try:
        plan = batch.prepare(cfg, options, args.provider, force=getattr(args, "force_new", False),
                             require_out=args.command == "gen")
    except (ValueError, TypeError, OSError, tasks.Conflict) as exc:
        return dict(status="blocked", error=str(exc)), 3
    q = plan["quote"]
    if args.command == "preflight":
        return q, 2 if q["warnings"] else 0
    if not batch.Budget(args, [plan]).reserve(q):
        return dict(status="blocked", task_key=q["task_key"], error="估价超过预算上限"), 3
    try:
        return tasks.execute(cfg, q["task_key"], plan=plan, tag=args.tag, force=args.force_new), 0
    except Exception as exc:
        return dict(task_key=q["task_key"], error=str(exc)), 3 if isinstance(exc, tasks.Conflict) else 1


def main(argv=None):
    clean = redact_data
    try:
        args = parser().parse_args(argv)
        if args.command == "init":
            if args.env_file is not None and args.local:
                raise ValueError("--env-file 与 --local 互斥")
            if args.from_stdin_json and args.from_json_file is not None:
                raise ValueError("--from-stdin-json 与 --from-json-file 互斥")
            result, code = config.initialize(args), 0
        else:
            cfg = config.load_config(env_file=args.env_file, data_dir=args.data_dir)
            clean = cfg.redact
            result, code = dispatch(cfg, args)
    except Exception as exc:
        code = 2 if isinstance(exc, batch.Confirmation) else 3 if isinstance(exc, tasks.Conflict) else 1
        result = {"error": str(exc)}
    print(json.dumps(clean(result), ensure_ascii=False, indent=None if "--json" in (
        sys.argv if argv is None else argv) else 2))
    return code


if __name__ == "__main__":
    # Keep JSON pipes UTF-8 on Windows regardless of the local console code page.
    for stream in (sys.stdin, sys.stdout):
        if not stream.isatty():
            stream.reconfigure(encoding="utf-8")
    sys.exit(main())
