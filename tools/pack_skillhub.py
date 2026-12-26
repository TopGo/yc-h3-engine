"""Build and audit a reproducible SkillHub archive from the distribution allowlist."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
import posixpath
import re
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OVERLAY = ROOT / ".skillhub-overlay"
TOP = ("SKILL.md", "manifest.json", "LICENSE", "THIRD_PARTY_NOTICES.md")
LIMIT = 20971520
MAX_FILES = 200

_E0_URL = "scys.com/skillhub/llms/run-report.md"
_LINK_RE = re.compile(r"(?<!!)\[[^\]]+\]\(([^)\s]+)\)")
_SECRET_PATTERNS = (
    ("疑似 API 密钥", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("疑似 Bearer 凭据", re.compile(r"Bearer\s+[A-Za-z0-9._-]{20,}")),
    ("疑似会员标识", re.compile(r"\bDS-[0-9a-f]{16,}\b", re.IGNORECASE)),
)


def _collect_entries(root: Path, overlay: Path | None) -> tuple[dict[str, bytes], list[str]]:
    entries: dict[str, bytes] = {}
    overlay_files: list[str] = []

    def add_file(path: Path, rel_posix: str, *, base: Path) -> None:
        if path.is_symlink() or not path.resolve().is_relative_to(base.resolve()):
            raise ValueError(f"拒绝打包外部或符号链接文件: {rel_posix}")
        if not path.is_file():
            raise ValueError(f"缺少必需文件: {rel_posix}")
        entries[rel_posix] = path.read_bytes()

    for name in TOP:
        add_file(root / name, name, base=root)

    for directory, extensions in (("references", {".md"}), ("scripts", {".py", ".json"})):
        base_dir = root / directory
        if not base_dir.is_dir():
            continue
        for path in sorted(base_dir.rglob("*")):
            if path.suffix not in extensions:
                continue
            rel = path.relative_to(root)
            if any(part.startswith(".") or part == "__pycache__" for part in rel.parts):
                continue
            add_file(path, rel.as_posix(), base=root)

    if overlay is not None:
        overlay_root = Path(overlay).expanduser().resolve()
        if not overlay_root.is_dir():
            raise ValueError(f"叠加目录不存在: {overlay_root}")
        refs_dir = overlay_root / "references"
        if refs_dir.is_dir():
            for path in sorted(refs_dir.rglob("*.md")):
                rel = path.relative_to(overlay_root)
                if any(part.startswith(".") for part in rel.parts):
                    continue
                add_file(path, rel.as_posix(), base=overlay_root)
                overlay_files.append(rel.as_posix())
        append_path = overlay_root / "SKILL.append.md"
        if append_path.exists():
            if append_path.is_symlink() or not append_path.resolve().is_relative_to(overlay_root):
                raise ValueError("拒绝读取外部或符号链接 SKILL.append.md")
            extra = append_path.read_text(encoding="utf-8").strip()
            if extra:
                base_skill = entries["SKILL.md"].decode("utf-8").rstrip()
                entries["SKILL.md"] = (base_skill + "\n\n" + extra + "\n").encode("utf-8")
                overlay_files.append("SKILL.append.md -> SKILL.md")

    return dict(sorted(entries.items())), overlay_files


def _parse_frontmatter(skill_text: str) -> tuple[dict[str, str], str]:
    lines = skill_text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("K1 失败: SKILL.md 必须以 YAML front matter (---) 开头")
    end_idx = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if end_idx is None:
        raise ValueError("K1 失败: SKILL.md 缺少 YAML front matter 结束标记 ---")
    fields: dict[str, str] = {}
    for line in lines[1:end_idx]:
        if ":" in line and not line.startswith((" ", "\t")):
            key, value = line.split(":", 1)
            fields[key.strip()] = value.strip()
    body = "\n".join(lines[end_idx + 1 :])
    return fields, body


def validate_entries(entries: dict[str, bytes]) -> dict[str, object]:
    issues: list[str] = []
    if len(entries) > MAX_FILES or sum(len(raw) for raw in entries.values()) > LIMIT:
        issues.append(f"K2 失败: 文件数超过 {MAX_FILES} 或总内容超过 20 MiB")
    for name in TOP:
        if name not in entries:
            issues.append(f"K2 失败: 缺少顶层文件 {name}")
    for rel in entries:
        parts = Path(rel).parts
        if Path(rel).is_absolute() or ".." in parts:
            issues.append(f"K2 失败: 非法路径 {rel}")
        if Path(rel).name == ".env" or Path(rel).name.startswith(".env."):
            issues.append(f"P4 失败: 禁止打包环境文件 {rel}")

    skill_text = entries.get("SKILL.md", b"").decode("utf-8", errors="replace")
    body = ""
    try:
        fm, body = _parse_frontmatter(skill_text)
        for key in ("name", "description"):
            if not fm.get(key):
                issues.append(f"K1 失败: SKILL.md front matter 缺少非空 {key}")
    except ValueError as exc:
        issues.append(str(exc))

    if _E0_URL not in body or "上报" not in body:
        issues.append("E0 失败: SKILL.md 正文缺少 SkillHub 运行上报引导句")

    for rel, raw in entries.items():
        if Path(rel).suffix.lower() != ".md":
            continue
        md_text = raw.decode("utf-8", errors="replace")
        parent = Path(rel).parent
        for raw_target in _LINK_RE.findall(md_text):
            target = raw_target.split("#", 1)[0].strip()
            if not target or target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            normalized = posixpath.normpath((parent / target).as_posix())
            if normalized.startswith("..") or normalized.startswith("/") or normalized not in entries:
                issues.append(f"K3 失败: {rel} 引用的 {raw_target} 未包含在压缩包内")

    try:
        manifest = json.loads(entries.get("manifest.json", b"{}").decode("utf-8"))
        if not isinstance(manifest, dict):
            raise ValueError("manifest.json 必须为 JSON 对象")
        code = manifest.get("code")
        if not isinstance(code, str) or not re.fullmatch(r"[a-z0-9-]+", code):
            issues.append("K4 失败: manifest.code 必须为小写字母、数字和连字符")
        if manifest.get("type") != "skill":
            issues.append("K4 失败: manifest.type 必须为 skill")
        if manifest.get("source") != "生财 SkillHub":
            issues.append("K4 失败: manifest.source 必须为「生财 SkillHub」")
        expected_url = f"https://scys.com/skillhub/skills/skl_{code}" if isinstance(code, str) else ""
        if expected_url and manifest.get("url") != expected_url:
            issues.append(f"K4 失败: manifest.url 必须为 {expected_url}")
        for key in ("version", "displayName", "description"):
            if not isinstance(manifest.get(key), str) or not manifest[key].strip():
                issues.append(f"K4 失败: manifest.{key} 不能为空")
        prompts = manifest.get("examplePrompts")
        if not isinstance(prompts, list) or len(prompts) < 3 or any(
            not isinstance(p, str) or not p.strip() for p in prompts
        ):
            issues.append("K4 失败: manifest.examplePrompts 须至少包含 3 条非空字符串")
        helps = manifest.get("itCanHelpYou")
        if not isinstance(helps, list) or not helps or any(not isinstance(h, str) or not h.strip() for h in helps):
            issues.append("K4 失败: manifest.itCanHelpYou 须为非空字符串列表")
        run_events = manifest.get("runEvents", [])
        if not isinstance(run_events, list) or len(run_events) > 10:
            issues.append("E1 失败: manifest.runEvents 须为长度不超过 10 的列表")
        else:
            seen_keys: set[str] = set()
            for ev in run_events:
                if not isinstance(ev, dict):
                    issues.append("E1 失败: runEvents 项必须为对象")
                    continue
                ev_key, ev_name, ev_when = ev.get("key"), ev.get("name"), ev.get("when")
                if not isinstance(ev_key, str) or not re.fullmatch(r"[a-z0-9_]{1,64}", ev_key) or ev_key in seen_keys:
                    issues.append(f"E1 失败: runEvents key 无效或重复 ({ev_key!r})")
                else:
                    seen_keys.add(ev_key)
                    if ev_key not in {"started", "completed", "failed"} and ev_key not in body:
                        issues.append(f"E1 失败: SKILL.md 正文缺少自定义事件 {ev_key} 的步骤标记")
                if not isinstance(ev_name, str) or not ev_name.strip() or "\n" in ev_name or len(ev_name) > 20:
                    issues.append(f"E1 失败: runEvents name 无效 ({ev_key!r})")
                if not isinstance(ev_when, str) or not ev_when.strip() or "\n" in ev_when or len(ev_when) > 100:
                    issues.append(f"E1 失败: runEvents when 无效 ({ev_key!r})")
    except (UnicodeDecodeError, ValueError) as exc:
        issues.append(f"K4 失败: manifest.json 解析失败 ({exc})")

    for rel, raw in entries.items():
        if Path(rel).suffix.lower() not in {".md", ".json", ".py", ".txt"}:
            continue
        text = raw.decode("utf-8", errors="ignore")
        for label, pattern in _SECRET_PATTERNS:
            if pattern.search(text):
                issues.append(f"P4 失败: {rel} 命中{label}")

    if issues:
        raise ValueError("；".join(issues))
    return {"passed": True, "checked": ["K1", "K2", "K3", "K4", "E0", "E1", "P4"]}


def build(out: Path | None = None, *, overlay: Path | None = None, check_only: bool = False) -> dict[str, object]:
    entries, overlay_files = _collect_entries(ROOT, overlay)
    checks = validate_entries(entries)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for rel, raw in entries.items():
            info = zipfile.ZipInfo(rel)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, raw, compress_type=zipfile.ZIP_DEFLATED)
    content = buf.getvalue()
    with zipfile.ZipFile(buf) as archive:
        names = archive.namelist()
        if len(content) > LIMIT or not set(TOP) <= set(names) or archive.testzip():
            raise ValueError("ZIP 校验失败")
        json.loads(archive.read("manifest.json"))
    report: dict[str, object] = {
        "size_bytes": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
        "file_count": len(names),
        "files": names,
        "overlay_used": bool(overlay_files),
        "overlay_files": overlay_files,
        "checks": checks,
    }
    if check_only:
        return report
    if out is None:
        out = Path(tempfile.mkdtemp(prefix="skillhub-")) / "yc-h3-engine.zip"
    out = out.expanduser().absolute()
    if out.suffix.lower() != ".zip":
        raise ValueError("需要 .zip 输出路径")
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("xb") as stream:
        stream.write(content)
    report["zip_path"] = str(out)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="构建并校验生财 SkillHub 发布包")
    parser.add_argument("--out", type=Path, help="输出 .zip 路径（默认写入系统临时目录）")
    parser.add_argument("--overlay", type=Path, help="可选叠加目录（默认在存在 .skillhub-overlay/ 时自动启用）")
    parser.add_argument("--no-overlay", action="store_true", help="忽略本地 .skillhub-overlay/，仅打包基础仓库内容")
    parser.add_argument("--check-only", action="store_true", help="仅执行合规校验，不落盘写入 .zip")
    parser.add_argument("--json", action="store_true", help="以紧凑 JSON 输出结果")
    args = parser.parse_args()
    selected_overlay = None if args.no_overlay else (
        args.overlay if args.overlay is not None else (DEFAULT_OVERLAY if DEFAULT_OVERLAY.is_dir() else None)
    )
    print(json.dumps(
        build(args.out, overlay=selected_overlay, check_only=args.check_only),
        ensure_ascii=False,
        indent=None if args.json else 2,
    ))
