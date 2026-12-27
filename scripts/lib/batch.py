"""Shared read-only preflight and invocation-scoped batch budgets."""
import json
import math
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import config, tasks, video_common as video, runninghub
from .fsutil import resolve_relative_subpath, sha256_file, sha256_bytes

FLAGS = {"no_music", "save_last_frame", "upscale_2x", "mute_reference_video"}
OPTIONS = {"workflow", "task", "seconds", "aspect", "width", "height", "megapixels", "steps",
           "seed", "mystic_strength", "out", "job_key", "prompt", "prompt_file", "id", *FLAGS, *video.MEDIA_LISTS}
PROMPT_SUFFIXES = {".txt", ".md"}
MAX_PROMPT_BYTES = 1_000_000
SUFFIXES = {"images": {".png", ".jpg", ".jpeg", ".webp"},
            "audios": {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac"},
            "videos": {".mp4", ".mov", ".mkv", ".webm"}}
UNITS = ("cny", "points")


class Confirmation(ValueError):
    pass


def media_inputs(args, base, provider, spec, seconds):
    caps = tasks.PROVIDERS[provider].workflow_media_caps(spec)
    media = {}
    for slot, allowed in SUFFIXES.items():
        files = args.get(slot, [])
        if not isinstance(files, list) or len(files) > caps[slot]:
            raise ValueError(f"{provider} 的 {slot} 必须为列表，最多 {caps[slot]} 项")
        media[slot] = []
        for filename in files:
            path = resolve_relative_subpath(base, filename, label=f"{slot} 文件")
            if path.suffix.lower() not in allowed or not path.is_file() or not path.stat().st_size:
                raise ValueError(f"缺少或不支持的 {slot} 文件 {path.name}")
            if provider == "chenyu" and path.stat().st_size > 100_000_000:
                raise ValueError("晨羽单文件上限 100 MB")
            item = {"path": path, "sha256": sha256_file(path)}
            if slot == "videos":
                item["use_audio"] = not args.get("mute_reference_video")
            if slot == "images" and not video.media_stream(video.default_ffprobe(path), "video"):
                raise ValueError(f"参考图无法解码 {path.name}")
            media[slot].append(item)
    specs = [video.reference_video_spec(v, a, window)
             for _, v, a, window in video.inspect_references(dict(media, seconds=seconds))]
    bindings = {}
    for slot, label in (("images", "Picture"), ("videos", "Video"), ("audios", "Audio")):
        offset = 0
        if slot == "audios" and specs and specs[0]["use_audio"]:
            bindings["<Audio 1>"] = {"file": media["videos"][0]["path"].name, "source": "<Video 1>"}
            offset = 1
        for i, item in enumerate(media[slot], offset + 1):
            bindings[f"<{label} {i}>"] = {"file": item["path"].name, "source": slot}
    return media, bindings, specs


def candidate(cfg, args, base, provider, prompt, out, task):
    config.api_key(cfg, provider)
    module = tasks.PROVIDERS[provider]
    workflow, spec = module.get_workflow_spec(args.get("workflow"))
    seconds = args.get("seconds", 5)
    if type(seconds) not in (int, float) or not 0.2 <= seconds <= 15:
        raise ValueError("seconds 应为 0.2–15")
    if not video.ffmpeg_bin() or not video.ffprobe_bin():
        raise ValueError("需要 ffmpeg 与 ffprobe")
    media, bindings, specs = media_inputs(args, base, provider, spec, seconds)
    errors, warnings = video.validate_h3_prompt(
        prompt, mode="t2va" if task == "t2v" else "ref2va", seconds=seconds,
        n_images=len(media["images"]), n_audios=sum(k.startswith("<Audio") for k in bindings),
        n_videos=len(specs), media_caps=module.workflow_media_caps(spec))
    if errors:
        raise ValueError("；".join(errors))
    if "bunny_crisp_motion" in prompt:
        warnings.append("bunny_crisp_motion 可能引入兔耳")
    quote = dict(selected_provider=provider, workflow=workflow, task=task, seconds=seconds,
                 frames=video.output_frames({"seconds": seconds}), out=str(out) if out else None,
                 prompt_bindings=bindings, warnings=warnings, video_specs=specs,
                 estimated_cny=None, estimated_points=None, save_last_frame=args.get("save_last_frame", False),
                 concurrency=tasks.limit(cfg, provider))
    module.prepare(cfg, spec, args, quote)
    plan = dict(quote=quote, prompt=prompt, spec=spec, media=media)
    if module is runninghub:
        runninghub.graph(plan, {k: ["None"] * len(v) for k, v in media.items()}, quote["seed"])
    else:
        tasks.limit(cfg, provider, "INFLIGHT")
    priced = any(quote["estimated_" + u] is not None for u in UNITS)
    quote["pricing_status"] = "estimated" if priced else "unpriced"
    if not priced:
        warnings.append("无可靠估价，需 --allow-unpriced")
    if not quote["width"]:
        warnings.append("此配置暂无实测尺寸，验片时检查正偶数宽高与画幅方向")
    quote["resolution"] = [quote["width"], quote["height"]] if quote["width"] else None
    identity = {k: v for k, v in quote.items() if k not in
                ("warnings", "concurrency", "cny_per_point", "estimated_points", "estimated_cny", "prompt_bindings")}
    identity.update(prompt=prompt, workflow_id=spec["workflow_id"],
                    hashes={k: [m["sha256"] for m in items] for k, items in media.items()})
    plan["request_hash"] = sha256_bytes(json.dumps(identity, sort_keys=True).encode())
    return plan


def prepare(cfg, args, provider=None, base=None, force=False, require_out=True):
    base = Path(base).resolve() if base is not None else cfg.cwd
    if not isinstance(args, dict) or set(args) - OPTIONS:
        raise ValueError("镜头含不支持的字段")
    if any(type(args[k]) is not bool for k in FLAGS & set(args)):
        raise ValueError("开关参数须为布尔值")
    if not args.get("out") and require_out:
        raise ValueError("缺少 out (.mp4)")
    out = tasks.output_path(args["out"], base=base) if args.get("out") else None
    if ("prompt" in args) == ("prompt_file" in args):
        raise ValueError("prompt 和 prompt_file 必须二选一")
    prompt = args.get("prompt")
    if "prompt_file" in args:
        prompt_path = resolve_relative_subpath(base, args["prompt_file"], label="prompt_file")
        if prompt_path.suffix.lower() not in PROMPT_SUFFIXES or not prompt_path.is_file():
            raise ValueError("prompt_file 必须为当前/批次目录内的 .txt 或 .md 文件")
        if prompt_path.stat().st_size > MAX_PROMPT_BYTES:
            raise ValueError("prompt_file 文件过大")
        prompt = prompt_path.read_text(encoding="utf-8-sig")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("提示词不能为空")
    prompt = video.apply_no_music_policy(prompt.strip(), args.get("no_music"))
    if cfg.redact([prompt, str(out)]) != [prompt, str(out)]:
        raise ValueError("提示词或输出路径包含凭据")
    inferred = "r2v" if any(args.get(k) for k in video.MEDIA_LISTS) else "t2v"
    task = args.get("task", inferred)
    if task != inferred:
        raise ValueError("单图和其他有素材请求请用 r2v，无素材请用 t2v")
    if args.get("mute_reference_video") and not args.get("videos"):
        raise ValueError("静音选项需要参考视频")
    if provider is not None and provider not in tasks.PROVIDERS:
        raise ValueError("未知通道")
    skipped = []
    for name in [provider] if provider else config.provider_order(cfg):
        try:
            plan = candidate(cfg, args, base, name, prompt, out, task)
            break
        except (ValueError, OSError) as exc:
            skipped.append({"provider": name, "reason": str(exc)})
    else:
        raise ValueError("；".join(f"{s['provider']} {s['reason']}" for s in skipped))
    q = plan["quote"]
    target = args.get("job_key", os.path.normcase(str(out)) if out else plan["request_hash"])
    if not isinstance(target, str) or not target.strip():
        raise ValueError("job_key 必须是非空字符串")
    key = sha256_bytes(target.encode())[:32]
    q.update(task_key=key, routing_skipped=skipped, status="ready")
    old = tasks.read(cfg, key)
    tasks.validate_existing(old, plan, force)
    if old:
        plan["previous_id"] = old["submission_id"]
    if old and not force:
        q["checkpoint"] = old["state"]
        if tasks.delivered(old, base=cfg.cwd):
            q.update(status="delivered", artifact_path=old["artifact_path"])
        elif old["fingerprint"] != config.credential_fingerprint(config.api_key(cfg, name)):
            raise tasks.Conflict("请恢复原单密钥后再续拉")
    return plan


def load(cfg, path, provider=None):
    batch_path = resolve_relative_subpath(cfg.cwd, path, label="批次文件")
    if batch_path.suffix.lower() != ".json" or not batch_path.is_file():
        raise ValueError("批次文件必须为当前目录内的 .json 文件")
    data = json.loads(batch_path.read_text(encoding="utf-8-sig"))
    if isinstance(data, list):
        data = {"items": data}
    if not isinstance(data, dict) or set(data) - {"items", "defaults", "provider", "tag"}:
        raise ValueError("批次须为数组或含 items 的对象")
    items, defaults = data.get("items"), data.get("defaults", {})
    if not isinstance(items, list) or not items or not isinstance(defaults, dict):
        raise ValueError("需要非空 items 数组，defaults 须为对象")
    if "tag" in data and not isinstance(data["tag"], str):
        raise ValueError("tag 须为字符串")
    plans, keys, ids = [], set(), set()
    for i, item in enumerate(items, 1):
        label = f"item_{i:02d}"
        try:
            if not isinstance(item, dict):
                raise ValueError("镜头须为对象")
            label = item.get("id", label)
            if not isinstance(label, str) or not label or label in ids:
                raise ValueError("id 必须是唯一非空字符串")
            ids.add(label)
            plan = prepare(cfg, defaults | item, provider or data.get("provider"), batch_path.parent)
            q = plan["quote"]
            if q["task_key"] in keys:
                raise ValueError("批内任务键重复")
            keys.add(q["task_key"])
            q["id"] = label
        except (ValueError, OSError, TypeError, KeyError, tasks.Conflict) as exc:
            plan = {"quote": dict(id=label, status="blocked", error=str(exc), warnings=[], prompt_bindings={})}
        plans.append(plan)
    return plans, data.get("tag")


def preview(plans):
    items = [p["quote"] for p in plans]
    ready = [q for q in items if q["status"] == "ready"]
    pending = [q for q in ready if not q.get("checkpoint")]
    summary = dict(total_items=len(items), ready_count=len(ready),
                   delivered_count=sum(q["status"] == "delivered" for q in items),
                   blocked_count=sum(q["status"] == "blocked" for q in items),
                   unpriced_count=sum(q["pricing_status"] == "unpriced" for q in pending))
    for u in UNITS:
        summary["estimated_total_" + u] = round(sum(q["estimated_" + u] or 0 for q in pending), 8)
    return {"items": items, "summary": summary}


class Budget:
    def __init__(self, args, plans):
        self.caps = {u: getattr(args, "max_" + u) for u in UNITS if getattr(args, "max_" + u) is not None}
        self.spent = dict.fromkeys(UNITS, 0)
        self.reserved = self.spent.copy()
        self.stopped = False
        self.lock = threading.Lock()
        if any(not math.isfinite(v) or v < 0 for v in self.caps.values()):
            raise ValueError("预算必须为有限非负数")
        for plan in plans:
            q = plan["quote"]
            if q.get("checkpoint"):
                continue
            if q["pricing_status"] == "unpriced":
                if not args.allow_unpriced:
                    raise Confirmation("未定价任务需明确传 --allow-unpriced")
            elif not any(q["estimated_" + u] is not None for u in self.caps):
                raise Confirmation("请先看 preflight 报价，再传对应 --max-cny 或 --max-points，跨币种需配置折算率")

    def reserve(self, q):
        if q.get("checkpoint"):
            return True
        with self.lock:
            for u, cap in self.caps.items():
                estimate = q["estimated_" + u] or 0
                if round(self.spent[u] + self.reserved[u] + estimate, 8) > cap:
                    self.stopped = True
            if self.stopped:
                return False
            for u in UNITS:
                self.reserved[u] += q["estimated_" + u] or 0
            return True

    def settle(self, q, result):
        if q.get("checkpoint"):
            return
        with self.lock:
            for u in UNITS:
                estimate = q["estimated_" + u] or 0
                self.reserved[u] -= estimate
                actual = result.get("actual_" + u)
                self.spent[u] += estimate if actual is None else actual


def run(cfg, plans, args, tag):
    budget = Budget(args, plans)
    limits = {p["quote"]["selected_provider"]: p["quote"]["concurrency"] for p in plans}
    slots = {k: threading.Semaphore(n) for k, n in limits.items()}
    workers = args.concurrency if args.concurrency is not None else sum(limits.values())
    if workers < 1:
        raise ValueError("concurrency 须为正整数")

    def worker(plan):
        q = plan["quote"]
        key = q["task_key"]
        result = dict(id=q["id"], task_key=key, provider=q["selected_provider"])
        if q["status"] == "delivered":
            return dict(result, status="reused_delivered", artifact_path=q["artifact_path"])
        with slots[result["provider"]]:
            if not budget.reserve(q):
                return dict(result, status="skipped_budget")
            try:
                done = tasks.execute(cfg, key, plan=plan, tag=tag)
                result.update(done, status="reused_delivered" if done.get("reused") else "delivered")
            except Exception as exc:
                result.update(status="failed", error=str(exc), conflict=isinstance(exc, tasks.Conflict))
                record = tasks.read(cfg, key) or {}
                for unit in UNITS:
                    result["actual_" + unit] = record.get("actual_" + unit)
            finally:
                budget.settle(q, result)
            return result

    with ThreadPoolExecutor(max_workers=min(workers, sum(limits.values()))) as pool:
        results = list(pool.map(worker, plans))
    summary = {k: sum(r["status"] == k for r in results) for k in ("delivered", "skipped_budget", "failed")}
    summary["reused"] = sum(r["status"] == "reused_delivered" for r in results)
    for u in UNITS:
        summary["actual_" + u] = round(sum(r.get("actual_" + u) or 0 for r in results), 8)
    code = 3 if summary["skipped_budget"] or any(r.get("conflict") for r in results) else int(bool(summary["failed"]))
    return {"items": results, "summary": summary}, code
