#!/usr/bin/env python3
"""http.py — 共享 HTTP GET 唯一实现（避免各调用点重复复制 http_get）。

纯 urllib，零第三方依赖，失败静默返回 None。
"""
import gzip
import urllib.request

_HEADERS = {"User-Agent": "Mozilla/5.0", "Accept-Encoding": "gzip"}


def http_get(url: str, timeout: int = 15) -> str | None:
    """GET 请求，失败返回 None。

    声明 `Accept-Encoding: gzip` 并解压响应；部分上游（如 AIHOT）只发压缩内容，
    不带该头会直接 406。
    """
    try:
        req = urllib.request.Request(url, headers=_HEADERS)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            headers = getattr(r, "headers", None) or {}
            if "gzip" in (headers.get("Content-Encoding") or "").lower():
                raw = gzip.decompress(raw)
            return raw.decode("utf-8", errors="ignore")
    except Exception:
        return None
