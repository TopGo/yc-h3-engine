"""Authenticated requests never follow redirects. Downloads are anonymous."""
import http.client
import json
import math
import mimetypes
import shutil
import urllib.error
import urllib.parse
import urllib.request
import uuid

from .fsutil import redact_secrets

ORIGINS = {"chenyu": "https://www.chenyu.cn", "runninghub": "https://www.runninghub.cn"}
TRANSIENT_HTTP_CODES = {408, 429, 500, 502, 503, 504}


class Rejected(RuntimeError):
    """Definite refusal before an order was accepted."""


class Transient(RuntimeError):
    pass


def number(raw):
    try:
        n = float(raw)
    except (ValueError, TypeError):
        return None
    return n if not isinstance(raw, bool) and math.isfinite(n) and n >= 0 else None


def multipart_file(fields: dict[str, str], filename: str, raw: bytes) -> tuple[bytes, str]:
    boundary = "h3-" + uuid.uuid4().hex
    mime = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    prefix = "".join(
        f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'
        for name, value in fields.items()
    )
    prefix += (
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f'Content-Type: {mime}\r\n\r\n'
    )
    body = prefix.encode("ascii") + raw + f"\r\n--{boundary}--\r\n".encode("ascii")
    return body, f"multipart/form-data; boundary={boundary}"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("拒绝认证请求重定向")


def checked_url(url, key):
    if not isinstance(url, str):
        raise ValueError("成片链接缺失")
    parsed = urllib.parse.urlsplit(url)
    decoded = urllib.parse.unquote(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or redact_secrets(decoded, key) != decoded):
        raise ValueError("拒绝不安全的成片链接")
    return url


class DownloadRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, key):
        self.key = key

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return urllib.request.Request(checked_url(urllib.parse.urljoin(req.full_url, newurl), self.key))


def download(url, dest, key):
    opener = urllib.request.build_opener(DownloadRedirect(key))
    try:
        with opener.open(checked_url(url, key), timeout=120) as response, dest.open("wb") as out:
            shutil.copyfileobj(response, out)
    except (ValueError, OSError, http.client.HTTPException):
        raise RuntimeError("成片下载失败，可用 jobs fetch 续拉") from None


def api(provider, key, path, payload=None, upload=None):
    running = provider == "runninghub"
    headers = {"Authorization": "Bearer " + key}
    body = None
    if upload:
        filename, raw, media_type = upload
        fields = ({"apiKey": key, "fileType": "input"} if running else
                  {"media_type": media_type, "purpose": "temp_input"})
        body, headers["Content-Type"] = multipart_file(fields, filename, raw)
    elif running or payload is not None:
        data = {**(payload or {}), "apiKey": key} if running else payload
        body = json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(ORIGINS[provider] + path, data=body, headers=headers)
    try:
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=120 if upload else 60) as response:
            reply = json.load(response)
    except urllib.error.HTTPError as exc:
        exc.close()
        error = Transient if exc.code in TRANSIENT_HTTP_CODES else RuntimeError
        if exc.code in (400, 401, 403, 422):
            error = Rejected
        raise error(f"{provider} HTTP {exc.code}") from None
    except (OSError, http.client.HTTPException, ValueError):
        raise Transient(f"{provider} 请求或响应异常") from None
    if not isinstance(reply, dict) or type(reply.get("code")) is not int:
        raise RuntimeError("无效 API 响应")
    return reply


def success(reply):
    if reply["code"] != 0:
        raise RuntimeError(f"API 请求失败，code={reply['code']}")
    return reply.get("data") or {}


def uploaded(provider, key, filename, raw, kind):
    running = provider == "runninghub"
    path = "/task/openapi/upload" if running else "/api/open/v2/assets"
    data = success(api(provider, key, path, upload=(filename, raw, kind)))
    value = data.get("fileName" if running else "asset_uri")
    decoded = urllib.parse.unquote(value or "")
    if not decoded.strip() or redact_secrets(decoded, key) != decoded or (
            not running and not decoded.startswith("asset://")):
        raise RuntimeError("素材上传未返回有效标识")
    return value
