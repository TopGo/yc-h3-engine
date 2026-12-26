from __future__ import annotations

import json
import math
import re
from pathlib import Path


from . import http_util as http
from .fsutil import ensure_real_path
from .video_common import FPS

REGISTRY_PATH = Path(__file__).parent / "workflows/chenyu_registry.json"
_ASPECTS = {"16:9", "9:16", "1:1", "4:3", "3:4", "3:2", "2:3", "21:9"}
_SIZE_LEVELS = {"0.2", "0.3", "0.4", "0.5", "0.6", "0.7", "0.8", "0.9", "0.98", "1.0", "1.2", "1.5", "1.8", "2.0"}
_SCALAR_NODES = {"combat", "upscale_2x", "aspect_ratio", "megapixels", "seconds", "prompt"}
_MEDIA_COUNTS = {"images": 9, "audios": 3}


def load_registry() -> dict:
    path = ensure_real_path(REGISTRY_PATH, must_exist=True, expect_dir=False)
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or set(data) != {"default", "workflows"}:
        raise ValueError("晨羽工作流注册表格式无效")
    workflows = data["workflows"]
    if not isinstance(workflows, dict) or set(workflows) != {"jinyu-hybrid", "jinyu-combat"}:
        raise ValueError("晨羽注册表必须登记金鱼文戏和武戏")
    if data["default"] != "jinyu-hybrid":
        raise ValueError("晨羽注册表的默认工作流必须为金鱼文戏")
    for name, spec in workflows.items():
        _validate_spec(name, spec)
    return data


def _validate_spec(name: str, spec: dict) -> None:
    fixed = {
        "combat": name == "jinyu-combat", "tasks": ["r2v", "t2v"], "prompt_mode": "ref2va",
        "min_seconds": 1, "max_seconds": 15, "default_aspect": "16:9",
    }
    numbers = ("compute_cny_per_minute", "creator_fee_cny", "default_megapixels", "min_megapixels", "max_megapixels")
    if not fixed["combat"]:
        numbers += ("compute_seconds_per_output_second",)
    strings = {
        "workflow_id": r"wf_[A-Za-z0-9]+", "revision_id": r"wfr_[A-Za-z0-9]+", "gpu_model": r"[0-9]+",
        "output_key": r"result_[0-9]+_gifs_[0-9]+",
    }
    if not isinstance(spec, dict) or set(spec) != {
        *fixed, *numbers, *strings, "aspect_options", "known_16_9_sizes", "nodes",
    }:
        raise ValueError("晨羽工作流字段不完整或包含未知字段")
    if any(type(spec[key]) is not type(value) or spec[key] != value for key, value in fixed.items()):
        raise ValueError("晨羽工作流任务、模式、画幅或秒数配置无效")
    if any(not isinstance(spec[key], str) or not re.fullmatch(pattern, spec[key]) for key, pattern in strings.items()):
        raise ValueError("晨羽工作流标识或输出键无效")
    if any(type(spec[key]) not in (int, float) or not 0 < spec[key] < math.inf for key in numbers):
        raise ValueError("晨羽工作流费率或像素配置无效")
    low, default, high = (spec[key] for key in ("min_megapixels", "default_megapixels", "max_megapixels"))
    if (low, default, high) != (0.2, 1.5, 2.0):
        raise ValueError("晨羽工作流像素范围无效")
    options = spec["aspect_options"]
    if not isinstance(options, dict) or set(options) != _ASPECTS or any(
        not isinstance(value, str) or not re.fullmatch(re.escape(aspect) + r" \([A-Za-z ]+\)", value)
        for aspect, value in options.items()
    ):
        raise ValueError("晨羽工作流画幅选项无效")
    sizes = spec["known_16_9_sizes"]
    if not isinstance(sizes, dict) or set(sizes) != _SIZE_LEVELS or any(
        not isinstance(size, list) or len(size) != 2
        or any(type(edge) is not int or edge <= 0 or edge % 2 for edge in size) or size[0] <= size[1]
        for size in sizes.values()
    ):
        raise ValueError("晨羽工作流 16:9 尺寸表无效")
    nodes = spec["nodes"]
    if not isinstance(nodes, dict) or set(nodes) != _SCALAR_NODES | _MEDIA_COUNTS.keys():
        raise ValueError("晨羽工作流节点字段无效")
    input_names = [nodes[key] for key in _SCALAR_NODES]
    for slot, count in _MEDIA_COUNTS.items():
        names = nodes[slot]
        if not isinstance(names, list) or len(names) != count:
            raise ValueError(f"晨羽工作流 {slot} 槽位数量无效")
        input_names.extend(names)
    if any(not isinstance(node, str) or not re.fullmatch(r"node_[0-9]+_[a-z_]+", node) for node in input_names):
        raise ValueError("晨羽工作流节点名无效")
    if len(set(input_names)) != len(input_names):
        raise ValueError("晨羽工作流包含重复节点输入")


def get_workflow_spec(name: str | None = None) -> tuple[str, dict]:
    registry = load_registry()
    workflow = name or registry["default"]
    if workflow not in registry["workflows"]:
        raise ValueError(f"未知晨羽工作流 {workflow!r}")
    return workflow, registry["workflows"][workflow]


def workflow_media_caps(spec: dict) -> dict[str, int]:
    return {"images": len(spec["nodes"]["images"]), "audios": len(spec["nodes"]["audios"]), "videos": 0}


def resolve_expected_size(
    spec: dict, aspect: str, megapixels: float, upscale_2x: bool = False,
) -> tuple[int, int] | None:
    if aspect != "16:9" or upscale_2x:
        return None
    size = spec["known_16_9_sizes"].get(str(float(megapixels)))
    return (size[0], size[1]) if size is not None else None


API = "/api/open/v2"
REMOTE_ID = re.compile(r"wfrun_[A-Za-z0-9_-]{1,122}")


def account(key):
    data = http.success(http.api("chenyu", key, API + "/balance/info"))
    balances = {k: http.number(data.get(k)) for k in ("balance", "card_balance")}
    if None in balances.values():
        raise ValueError("无法读取晨羽双钱包余额")
    if balances["balance"] < 0.03:
        balances["balance_warning"] = "现金不足 0.03 元创作者费"
    return balances


def prepare(cfg, spec, args, p):
    invalid = set(args) & {"width", "height", "steps", "seed", "mystic_strength"}
    if invalid or args.get("mute_reference_video"):
        raise ValueError(f"晨羽不支持这些参数 {sorted(invalid)} 或视频静音")
    seconds = p["seconds"]
    if not 1 <= seconds <= 15 or int(seconds) != seconds:
        raise ValueError("晨羽秒数须为 1–15 整数")
    aspect = args.get("aspect", "16:9")
    mp = args.get("megapixels", 1.5)
    if aspect not in spec["aspect_options"] or type(mp) not in (float, int) or not 0.2 <= mp <= 2:
        raise ValueError("请检查晨羽画幅与 megapixels (0.2–2.0)")
    upscale = args.get("upscale_2x", False)
    size = resolve_expected_size(spec, aspect, mp, upscale)
    p.update(seconds=int(seconds), aspect=aspect, megapixels=float(mp), upscale_2x=upscale,
             width=size[0] if size else None, height=size[1] if size else None)
    if not spec["combat"] and mp == 1.5 and not upscale:
        output_seconds = p["frames"] / FPS
        p["estimated_cny"] = round(output_seconds * spec["compute_seconds_per_output_second"]
                                   * spec["compute_cny_per_minute"] / 60 + spec["creator_fee_cny"], 6)


def payload(plan, names, submission_id):
    spec, p = plan["spec"], plan["quote"]
    nodes = spec["nodes"]
    inputs = {
        nodes["combat"]: spec["combat"], nodes["upscale_2x"]: p["upscale_2x"],
        nodes["aspect_ratio"]: spec["aspect_options"][p["aspect"]], nodes["megapixels"]: p["megapixels"],
        nodes["seconds"]: p["seconds"], nodes["prompt"]: plan["prompt"],
    }
    for slot in ("images", "audios"):
        inputs.update(dict.fromkeys(nodes[slot]))
        inputs.update(zip(nodes[slot], names[slot]))
    return {"workflow_id": spec["workflow_id"], "revision_id": spec["revision_id"],
            "idempotency_key": submission_id, "accept_external_cost_risk": False, "inputs": inputs}


def submit(key, body):
    reply = http.api("chenyu", key, API + "/workflow/run/submit", body)
    run_id = (reply.get("data") or {}).get("run_order_id")
    if not run_id and reply["code"] in (400, 401, 403, 422):
        raise http.Rejected(f"晨羽拒单 {reply['code']}")
    if reply["code"] == 0:
        return run_id


def poll(key, record):
    reply = http.api("chenyu", key, API + "/workflow/run/info?run_order_id=" + record["remote_task_id"])
    if reply["code"] in http.TRANSIENT_HTTP_CODES:
        return None
    http.success(reply)
    data = reply.get("data")
    if not isinstance(data, dict):
        raise ValueError("晨羽轮询 data 须为对象")
    state = data.get("run_status")
    sink = record.get("_status_sink") if isinstance(record, dict) else None
    if state in ("queued", "pending", "running", "processing", "pending_review", "submitting", "initializing"):
        if isinstance(sink, list):
            sink.append(state)
        return None
    if state not in ("succeeded", "failed", "cancelled", "canceled", "expired_or_missing", "not_found"):
        raise ValueError("晨羽返回未知任务状态")
    if isinstance(sink, list):
        sink.append(state)
    amount = http.number(data.get("final_amount")) if data.get("settlement_status") == "settled" else None
    if state != "succeeded":
        return ("cancelled" if state in ("cancelled", "canceled") else "failed"), None, amount, None
    manifest = data.get("candidate_output_manifest")
    if manifest is None:
        manifest = []
    elif not isinstance(manifest, list):
        raise ValueError("晨羽 candidate_output_manifest 须为列表")
    names = []
    for item in manifest:
        if not isinstance(item, dict):
            raise ValueError("晨羽输出清单项须为对象")
        if item.get("type") == "video" and isinstance(item.get("name"), str):
            names.append(item["name"])
    names.append(get_workflow_spec(record["workflow"])[1]["output_key"])
    outputs = data.get("outputs")
    if outputs is None:
        outputs = {}
    elif not isinstance(outputs, dict):
        raise ValueError("晨羽 outputs 须为对象")
    for name in names:
        urls = outputs.get(name)
        if urls is None:
            urls = []
        elif not isinstance(urls, list) or (urls and not isinstance(urls[0], str)):
            raise ValueError("晨羽 outputs 中的视频地址须为字符串列表")
        if urls:
            return "succeeded", urls[0], amount, None
    return "succeeded", None, amount, None
