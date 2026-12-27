"""Read-only merged settings and explicit private .env updates."""
from __future__ import annotations

import json
import os
import re
import tempfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType

from .fsutil import (
    _validate_path_segments,
    atomic_write_bytes,
    ensure_real_subpath,
    file_lock,
    is_secret_key,
    mkdir_safe,
    read_bytes_no_follow,
    redact_data,
    resolve_relative_subpath,
    sha256_bytes,
)

_ASSIGNMENT = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*")
_DOUBLE_QUOTED = re.compile(r'"((?:[^"\\]|\\.)*)"')
_SINGLE_QUOTED = re.compile(r"'([^']*)'")
_ESCAPES = {"n": "\n", "r": "\r", "t": "\t", '"': '"', "\\": "\\", "b": "\b", "f": "\f"}
_KNOWN_API_KEY_NAMES = {"RUNNINGHUB_API_KEY", "CHENYU_API_KEY"}
_NON_SECRET_LITERALS = {"", "0", "1", "true", "false", "yes", "no", "on", "off", "none", "null"}


def default_data_dir() -> Path:
    return Path.home() / ".yc-h3-engine"


def global_env_path() -> Path:
    return default_data_dir() / ".env"


def _validate_env_filename(path: Path, label: str) -> None:
    name = path.name
    if not (name == ".env" or name.startswith(".env.") or path.suffix.lower() == ".env"):
        raise ValueError(f"{label} 须使用 .env 或 *.env 文件名")


def resolve_env_file(working_dir: Path, env_file: Path | str, *, label: str = "--env-file") -> Path:
    path = resolve_relative_subpath(working_dir, env_file, label=label)
    _validate_env_filename(path, label)
    if path.exists() and not path.is_file():
        raise ValueError(f"{label} 必须是普通文件")
    return path


def resolve_data_dir(base: Path, raw_dir: Path | str, *, label: str) -> Path:
    path = resolve_relative_subpath(base, raw_dir, label=label)
    if path.exists() and not path.is_dir():
        raise ValueError(f"{label} 必须是目录")
    return path


def _checked_default_data_dir() -> Path:
    raw = default_data_dir()
    if raw.is_symlink():
        raise ValueError("默认数据目录不能是符号链接")
    if raw.exists() and not raw.is_dir():
        raise ValueError("默认数据目录必须是目录")
    return raw.resolve()


def _resolve_init_json_file(working_dir: Path, raw_value: Path | str) -> Path:
    if not isinstance(raw_value, (str, os.PathLike)):
        raise ValueError("--from-json-file 必须是字符串路径")
    text = os.fspath(raw_value)
    if not isinstance(text, str) or not text.strip():
        raise ValueError("未找到 --from-json-file 指定的 JSON 文件")
    _validate_path_segments(text, label="--from-json-file", allow_absolute=True)
    if text.startswith("~"):
        raise ValueError("--from-json-file 不能使用 ~ 路径")
    raw = Path(text)
    if raw.suffix.lower() != ".json":
        raise ValueError("--from-json-file 必须是 .json 文件")
    if not raw.is_absolute() and not raw.drive and not raw.anchor and not text.startswith(("/", "\\")):
        checked = resolve_relative_subpath(working_dir, raw, label="--from-json-file")
    else:
        temp_roots: list[tuple[Path, Path]] = []
        primary_tmp = Path(tempfile.gettempdir())
        temp_roots.append((primary_tmp, primary_tmp.resolve()))
        if os.name != "nt" and Path("/tmp").is_dir():
            temp_roots.append((Path("/tmp"), Path("/tmp").resolve()))
        checked = None
        for raw_root, resolved_root in temp_roots:
            for candidate_root in (raw_root, resolved_root):
                try:
                    rel = raw.relative_to(candidate_root)
                except ValueError:
                    continue
                if rel.parts:
                    checked = resolve_relative_subpath(resolved_root, rel, label="--from-json-file")
                    break
            if checked is not None:
                break
        if checked is None:
            raise ValueError("--from-json-file 仅允许当前目录内的相对 .json 路径或系统临时目录内的 .json 文件")
    if not checked.is_file():
        raise ValueError("未找到 --from-json-file 指定的 JSON 文件")
    if checked.stat().st_size > 65_536:
        raise ValueError("--from-json-file 文件过大")
    return checked


def _parse_line(line: str, line_number: int) -> tuple[str, str, str] | None:
    if not line.strip() or line.lstrip().startswith("#"):
        return None
    error = ValueError(f".env 第 {line_number} 行格式无效")
    match = _ASSIGNMENT.match(line)
    if match is None:
        raise error
    key, raw = match.group(1), line[match.end():]
    if raw.startswith(("'", '"')):
        pattern = _SINGLE_QUOTED if raw[0] == "'" else _DOUBLE_QUOTED
        quoted = pattern.match(raw)
        if quoted is None:
            raise error
        value, tail = quoted.group(1), raw[quoted.end():]
        if tail.strip() and not tail.lstrip().startswith("#"):
            raise error
        if raw[0] == '"':
            value = re.sub(
                r"\\(?:u[0-9a-fA-F]{4}|.)",
                lambda m: chr(int(m[0][2:], 16)) if len(m[0]) == 6 else _ESCAPES.get(m[0][1], m[0]),
                value,
            )
        return key, value, tail
    value, comment, remainder = raw.partition("#")
    return key, value.strip(), value[len(value.rstrip()):] + comment + remainder


def _parse_env(text: str) -> dict[str, str]:
    values = {}
    for number, line in enumerate(text.split("\n"), 1):
        if parsed := _parse_line(line.rstrip("\r"), number):
            key, value, _ = parsed
            values[key] = value
    return values


def read_env_file(path: Path | str) -> dict[str, str]:
    """Read a UTF-8 .env file without modifying process settings or disk."""
    target = Path(path)
    if target.parent.is_symlink() or target.is_symlink():
        raise ValueError(".env 不能是符号链接")
    try:
        raw = read_bytes_no_follow(target, label=".env").decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError(".env 必须为 UTF-8 编码") from None
    return _parse_env(raw)


def update_env_file(path: Path | str, updates: Mapping[str, str], *, overwrite: bool = False) -> Path:
    """Atomically create or update .env, preserving existing keys by default."""
    target = Path(path)
    if not target.is_absolute():
        target = Path.cwd().resolve() / target
    if target.parent.is_symlink() or target.is_symlink():
        raise ValueError(".env 不能是符号链接")
    for key, value in updates.items():
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key) or not isinstance(value, str):
            raise ValueError(".env 更新须使用有效键名与字符串值")
    with file_lock(target.with_name(f".{target.name}.lock")):
        if target.is_symlink():
            raise ValueError(".env 不能是符号链接")
        exists = target.exists()
        raw = target.read_bytes() if exists else b""
        try:
            original = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValueError(".env 必须为 UTF-8 编码") from None
        lines = re.findall(r"[^\n]*\n|[^\n]+$", original)
        newline = "\r\n" if "\r\n" in original else "\n"
        seen = set()
        edited = []
        for number, line in enumerate(lines, 1):
            body = line.rstrip("\r\n")
            ending = line[len(body):]
            parsed = _parse_line(body, number)
            if parsed is not None:
                key, _, tail = parsed
                seen.add(key)
                if overwrite and key in updates:
                    prefix = _ASSIGNMENT.match(body)[0]
                    line = prefix + json.dumps(updates[key], ensure_ascii=False) + tail + ending
            edited.append(line)
        added = [f"{key}={json.dumps(value, ensure_ascii=False)}{newline}" for key, value in updates.items() if key not in seen]
        if added and edited and not edited[-1].endswith(("\r", "\n")):
            edited.append(newline)
        updated = "".join(edited + added).encode("utf-8")
        if raw.startswith(b"\xef\xbb\xbf"):
            updated = b"\xef\xbb\xbf" + updated
        if not exists or updated != raw:
            atomic_write_bytes(target, updated)
        if os.name != "nt":
            os.chmod(target, 0o600)
    return target


def credential_fingerprint(credential: str) -> str:
    return sha256_bytes(credential.strip().encode("utf-8"))


def _secret_values(layers: Iterable[Mapping[str, str]]) -> frozenset[str]:
    secrets = set()
    for layer in layers:
        for key, value in layer.items():
            if not is_secret_key(key):
                continue
            cleaned = value.strip()
            if cleaned.lower() in _NON_SECRET_LITERALS:
                continue
            if len(cleaned) < 6 and key.upper() not in _KNOWN_API_KEY_NAMES:
                continue
            secrets.add(value)
    return frozenset(secrets)


@dataclass(frozen=True)
class EngineConfig:
    data_dir: Path
    cwd: Path
    env_files: tuple[Path, ...]  # Lowest to highest priority.
    _values: Mapping[str, str] = field(repr=False)
    secrets: frozenset[str] = field(repr=False)
    key_sources: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    workbench: Mapping[str, object] = field(default_factory=lambda: MappingProxyType({"detected": False}))

    def get(self, key: str, default: str | None = None) -> str | None:
        return self._values.get(key, default)

    def key_source(self, key: str) -> str | None:
        return self.key_sources.get(key)

    def redaction_secrets(self, *runtime_tokens: str) -> frozenset[str]:
        return self.secrets.union(token for token in runtime_tokens if token)

    def redact(self, value, *runtime_tokens: str):
        return redact_data(value, *self.redaction_secrets(*runtime_tokens))


def _find_workbench_env(working_dir: Path) -> Path | None:
    """Locate an explicit workbench-env.json in the current workspace or its ancestors."""
    for directory in (working_dir, *working_dir.parents):
        candidate = directory / "workbench-env.json"
        if candidate.is_file() and not candidate.is_symlink():
            return candidate
    return None


def _safe_expanduser(raw: str) -> Path | None:
    try:
        return Path(raw).expanduser()
    except (RuntimeError, OSError):
        return None


def _load_workbench_fallback(working_dir: Path, environ: Mapping[str, str]) -> tuple[dict[str, str], dict[str, object]]:
    """Read-only fallback for RUNNINGHUB_API_KEY when running inside an explicit workbench workspace."""
    env_file = _find_workbench_env(working_dir)
    explicit_dir = (environ.get("CRW_DATA_DIR") or "").strip()
    if env_file is None and not explicit_dir:
        return {}, {"detected": False}
    wb_cfg: dict = {}
    if env_file is not None:
        try:
            loaded = json.loads(env_file.read_text(encoding="utf-8-sig"))
            if isinstance(loaded, dict):
                wb_cfg = loaded
        except (OSError, ValueError):
            wb_cfg = {}
    wb_data_dir = wb_cfg.get("data_dir").strip() if isinstance(wb_cfg.get("data_dir"), str) else ""
    raw_data_dir = explicit_dir or wb_data_dir
    data_dir_base = working_dir if explicit_dir else (env_file.parent if env_file is not None else working_dir)
    data_dir_path: Path | None = None
    if raw_data_dir:
        candidate = _safe_expanduser(raw_data_dir)
        if candidate is not None:
            try:
                if not candidate.is_absolute():
                    data_dir_path = resolve_relative_subpath(data_dir_base, candidate, label="workbench data_dir")
                elif not candidate.is_symlink():
                    data_dir_path = candidate.resolve()
            except (OSError, ValueError):
                data_dir_path = None
    info: dict[str, object] = {
        "detected": True,
        "env_file": str(env_file) if env_file is not None else None,
        "url": wb_cfg.get("url") if isinstance(wb_cfg.get("url"), str) else None,
        "data_dir": str(data_dir_path) if data_dir_path is not None else None,
    }
    if data_dir_path is None:
        return {}, info
    settings_path = data_dir_path / "settings.json"
    if settings_path.is_symlink() or not settings_path.is_file():
        return {}, info
    try:
        settings = json.loads(settings_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}, info
    if not isinstance(settings, dict):
        return {}, info
    raw_key_file = settings.get("runninghub_key_file")
    if not isinstance(raw_key_file, str) or not raw_key_file.strip():
        return {}, info
    key_path = _safe_expanduser(raw_key_file.strip().replace("{data}", str(data_dir_path)))
    if key_path is None:
        return {}, info
    if not key_path.is_absolute():
        key_path = data_dir_path / key_path
    try:
        key_path = ensure_real_subpath(data_dir_path, key_path, label="workbench runninghub_key_file")
    except ValueError:
        return {}, info
    if not key_path.is_file():
        return {}, info
    try:
        if key_path.stat().st_size > 4096:
            return {}, info
        lines = [line.strip() for line in key_path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    except (OSError, UnicodeDecodeError):
        return {}, info
    if len(lines) != 1 or not re.fullmatch(r"[!-~]+", lines[0]):
        return {}, info
    return {"RUNNINGHUB_API_KEY": lines[0]}, info


def load_config(
    *, env_file: Path | str | None = None, data_dir: Path | str | None = None,
    cwd: Path | str | None = None, environ: Mapping[str, str] | None = None,
) -> EngineConfig:
    """Merge independent config sources by key without creating anything."""
    working_dir = Path(cwd or Path.cwd()).resolve()
    environment = dict(os.environ if environ is None else environ)
    wb_values, wb_info = _load_workbench_fallback(working_dir, environment)
    layers: list[tuple[Mapping[str, str], Path, str]] = []
    if wb_values:
        layers.append((wb_values, working_dir, "workbench"))
    layers.append((environment, working_dir, "environ"))
    env_files: list[Path] = []
    try:
        global_candidate: Path | None = global_env_path()
    except (RuntimeError, OSError):
        global_candidate = None
    explicit = resolve_env_file(working_dir, env_file) if env_file is not None else None
    for candidate, required, allow_denied, source_name in (
        (global_candidate, False, True, "global_env"),
        (working_dir / ".env", False, False, "local_env"),
        (explicit, True, False, "env_file"),
    ):
        if candidate is None:
            continue
        try:
            layer = read_env_file(candidate)
            absolute = candidate.resolve()
        except FileNotFoundError:
            if required:
                raise FileNotFoundError("未找到 --env-file 指定的 .env") from None
            continue
        except PermissionError:
            if not allow_denied:
                raise
            continue
        if absolute in env_files:
            previous = env_files.index(absolute)
            env_files.pop(previous)
            offset = 2 if wb_values else 1
            layers.pop(previous + offset)
        env_files.append(absolute)
        layers.append((layer, absolute.parent, source_name))

    values: dict[str, str] = {}
    key_sources: dict[str, str] = {}
    data_dir_base = working_dir
    for layer, base, source_name in layers:
        for key, value in layer.items():
            if value.strip():
                values[key] = value
                key_sources[key] = source_name
                if key == "YC_H3_DATA_DIR":
                    data_dir_base = base
    if data_dir is not None:
        root = resolve_data_dir(working_dir, data_dir, label="--data-dir")
    elif (selected_dir := values.get("YC_H3_DATA_DIR")) is not None:
        root = resolve_data_dir(data_dir_base, selected_dir.strip(), label="YC_H3_DATA_DIR")
    else:
        try:
            root = _checked_default_data_dir()
        except (RuntimeError, OSError):
            root = resolve_data_dir(working_dir, ".yc-h3-engine", label="默认数据目录")
    return EngineConfig(
        root, working_dir, tuple(env_files), MappingProxyType(values),
        _secret_values(layer for layer, _, _ in layers),
        MappingProxyType(key_sources), MappingProxyType(wb_info),
    )


PROVIDERS = ("chenyu", "runninghub")
FIELDS = ("CHENYU_API_KEY", "RUNNINGHUB_API_KEY",
          "RUNNINGHUB_CNY_PER_POINT", "YC_H3_PROVIDER_ORDER")
OPTIONAL = ("YC_H3_DATA_DIR",
            "YC_H3_CHENYU_MAX_CONCURRENCY", "YC_H3_CHENYU_MAX_INFLIGHT",
            "YC_H3_RUNNINGHUB_MAX_CONCURRENCY")


def provider_order(cfg):
    names = [n.strip() for n in cfg.get("YC_H3_PROVIDER_ORDER", ",".join(PROVIDERS)).split(",")]
    if not set(names) <= set(PROVIDERS) or len(set(names)) != len(names):
        raise ValueError("YC_H3_PROVIDER_ORDER 应为不重复的通道名，用逗号分隔")
    return names


def api_key(cfg, provider):
    name = provider.upper() + "_API_KEY"
    value = cfg.get(name, "").strip(" \t")
    if not re.fullmatch(r"[!-~]+", value):
        raise ValueError(f"缺少或无效的 {name}")
    return value


def initialize(args):
    import getpass
    import sys
    working_dir = Path.cwd().resolve()
    if args.env_file is not None:
        target_env = resolve_env_file(working_dir, args.env_file)
    elif args.local:
        target_env = working_dir / ".env"
        if target_env.is_symlink():
            raise ValueError(".env 不能是符号链接")
    else:
        target_env = global_env_path()
        if target_env.parent.is_symlink() or target_env.is_symlink():
            raise ValueError(".env 不能是符号链接")
    json_file = getattr(args, "from_json_file", None)
    if json_file is not None:
        source = _resolve_init_json_file(working_dir, json_file)
        try:
            raw = source.read_bytes().decode("utf-8-sig")
            data = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ValueError("JSON 配置文件格式无效，须为 UTF-8 JSON 对象") from None
        if not isinstance(data, dict) or set(data) - set(FIELDS + OPTIONAL):
            raise ValueError("JSON 配置只接受支持的环境变量组成的 JSON 对象")
    elif args.from_stdin_json:
        try:
            data = json.load(sys.stdin)
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ValueError("stdin JSON 格式无效") from None
        if not isinstance(data, dict) or set(data) - set(FIELDS + OPTIONAL):
            raise ValueError("stdin 只接受支持的环境变量组成的 JSON 对象")
    else:
        if not sys.stdin.isatty():
            raise ValueError("请在终端运行，或使用 --from-json-file / --from-stdin-json")
        data = {}
        for name in FIELDS:
            read = getpass.getpass if is_secret_key(name) else input
            data[name] = read(name + " (留空跳过) ")
    values = {k: str(v).strip() for k, v in data.items() if v is not None and str(v).strip()}
    if not values:
        raise ValueError("未提供配置")
    for field, value in values.items():
        if field.endswith("_API_KEY"):
            api_key(values, field.split("_")[0])
        elif field == "YC_H3_PROVIDER_ORDER":
            provider_order(values)
        elif field == "YC_H3_DATA_DIR":
            resolve_data_dir(target_env.parent, value, label="YC_H3_DATA_DIR")
        elif "MAX_" in field and (not value.isdecimal() or int(value) <= 0):
            raise ValueError("并发与在途上限须为正整数")
        elif field.endswith("_PER_POINT"):
            try:
                if not 0 < float(value) < float("inf"):
                    raise ValueError
            except ValueError:
                raise ValueError("积分折算率须为有限正数") from None
    if args.env_file is not None:
        mkdir_safe(working_dir, target_env.parent, label="--env-file 目录")
    return {"env_file": str(update_env_file(target_env, values, overwrite=args.update))}
