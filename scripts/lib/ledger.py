"""One usage row per submission. Missing settlement stays unknown."""
import json
import os
from datetime import datetime, timezone

from .fsutil import atomic_write_text, file_lock

AMOUNTS = ("actual_cny", "actual_points", "estimated_cny", "estimated_points")


def rows(path):
    if path.exists():
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                if line.strip():
                    yield json.loads(line)


def append(cfg, record):
    path = cfg.data_dir / "ledger/usage.jsonl"
    with file_lock(path.with_suffix(".lock")):
        existing = list(rows(path))
        for row in existing:
            if row["submission_id"] != record["submission_id"]:
                continue
            updates = {key: record[key] for key in ("actual_cny", "actual_points")
                       if row.get(key) is None and record.get(key) is not None}
            if updates:
                if record.get("remote_task_id") is not None:
                    updates["remote_task_id"] = record["remote_task_id"]
                row.update(cfg.redact(updates))
                atomic_write_text(path, "".join(json.dumps(r, ensure_ascii=False, allow_nan=False) + "\n"
                                                for r in existing))
            return
        fields = ("provider", "tag", "task_key", "submission_id", "remote_task_id", *AMOUNTS)
        row = {k: record.get(k) for k in fields}
        row["timestamp"] = datetime.now(timezone.utc).isoformat()
        with path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(cfg.redact(row), ensure_ascii=False, allow_nan=False) + "\n")
            stream.flush()
            os.fsync(stream.fileno())


def summary(cfg, args):
    since = datetime.fromisoformat(args.since.replace("Z", "+00:00")).astimezone() if args.since else None
    empty = {"count": 0, **dict.fromkeys(AMOUNTS, 0)}
    total = dict(empty, by_provider={})
    for row in rows(cfg.data_dir / "ledger/usage.jsonl"):
        provider = row["provider"]
        if (args.provider and provider != args.provider or args.tag and row.get("tag") != args.tag or
                since and datetime.fromisoformat(row["timestamp"]) < since):
            continue
        for group in (total, total["by_provider"].setdefault(provider, empty.copy())):
            group["count"] += 1
            for field in AMOUNTS:
                group[field] = round(group[field] + (row.get(field) or 0), 8)
    return total
