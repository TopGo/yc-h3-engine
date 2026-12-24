"""Build a reproducible SkillHub archive from the distribution allowlist."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
TOP = ("SKILL.md", "manifest.json", "LICENSE", "THIRD_PARTY_NOTICES.md")
LIMIT = 20971520


def build(out):
    files = [ROOT / name for name in TOP]
    for directory, extensions in (("references", {".md"}), ("scripts", {".py", ".json"})):
        files.extend(sorted(p for p in (ROOT / directory).rglob("*") if p.suffix in extensions
                            and not any(part.startswith(".") or part == "__pycache__"
                                        for part in p.relative_to(ROOT).parts)))
    if len(files) > 200 or sum(p.stat().st_size for p in files) > LIMIT:
        raise ValueError("文件数超过 200 或内容超过 20 MiB")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for path in files:
            if path.is_symlink() or not path.resolve().is_relative_to(ROOT):
                raise ValueError("拒绝打包外部文件")
            info = zipfile.ZipInfo(path.relative_to(ROOT).as_posix())
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
    content = buf.getvalue()
    with zipfile.ZipFile(buf) as archive:
        names = archive.namelist()
        if len(content) > LIMIT or not set(TOP) <= set(names) or archive.testzip():
            raise ValueError("ZIP 校验失败")
        json.loads(archive.read("manifest.json"))
    if out is None:
        out = Path(tempfile.mkdtemp(prefix="skillhub-")) / "yc-h3-engine.zip"
    out = out.expanduser().absolute()
    if out.suffix.lower() != ".zip":
        raise ValueError("需要 .zip 输出路径")
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("xb") as stream:
        stream.write(content)
    return dict(zip_path=str(out), size_bytes=len(content), sha256=hashlib.sha256(content).hexdigest(),
                file_count=len(names), files=names)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    print(json.dumps(build(args.out), ensure_ascii=False, indent=None if args.json else 2))
