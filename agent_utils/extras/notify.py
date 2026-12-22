#!/usr/bin/env python3
"""notify.py — 通知渲染 + 企业微信 webhook 发送。

渲染统一通知格式；发送只做「机械发送」：webhook HTTP 封装 + 错误码识别，
发送前统一剥 markdown（企业微信 text 消息只支持纯文本）。webhook URL 由调用方传入。

多机约定（2026-12-21）：同一个群机器人被多台机器共用，所以渲染里固定带一行
「🖥 设备：<host>」，避免分不清通知来自哪台机器。设备标识的取法：
  1. OPS_HOST / NOTIFY_DEVICE 环境变量（临时覆盖）
  2. ~/.config/agent-utils/host 文件（常态入口，可用 NOTIFY_HOST_FILE 覆盖路径）
  3. hostname 短名（兜底）
"""
from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.request
from datetime import datetime

from ..markdown import md_to_text
from ..text import utf8_bytes

DEFAULT_TIMEOUT = 10
# 企业微信 text 消息 content 上限约 2000 字节（utf-8），超长直接截断
MAX_CONTENT_BYTES = 1900
_TRUNCATE_MARKER = "…（超长已截断）"

TYPES_ZH = {
    "health": "健康体检",
    "error": "报错异常",
    "system": "系统维护",
    "model": "模型状态",
    "memory": "记忆维护",
    "unknown": "未知",
}

_SEP = "────────────"

HOST_FILE = os.path.expanduser("~/.config/agent-utils/host")


def _host_file() -> str:
    """host 文件路径：NOTIFY_HOST_FILE 环境变量可覆盖默认位置。"""
    override = (os.environ.get("NOTIFY_HOST_FILE") or "").strip()
    return os.path.expanduser(override) if override else HOST_FILE


def detect_device() -> str:
    """本机设备标识：环境变量 → host 文件 → hostname 短名。"""
    for key in ("OPS_HOST", "NOTIFY_DEVICE"):
        value = (os.environ.get(key) or "").strip()
        if value:
            return value
    try:
        with open(_host_file(), encoding="utf-8") as f:
            host = f.read().strip()
        if host:
            return host
    except OSError:
        pass
    name = socket.gethostname().strip()
    return name.split(".")[0] if name else "unknown"


def render(
    ntype: str,
    title: str,
    body: str,
    now: str | None = None,
    device: str | None = None,
) -> str:
    """统一通知格式渲染（标题 / 时间 / 设备 / 类型 / 正文）。

    device 缺省时自动识别本机；显式传空字符串表示这条不带设备行（少见的例外）。
    """
    if now is None:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if device is None:
        device = detect_device()
    zh = TYPES_ZH.get(ntype, TYPES_ZH["unknown"])
    lines = [f"【{zh}】{title}", _SEP, f"🕐 时间：{now}"]
    if device:
        lines.append(f"🖥 设备：{device}")
    lines += [f"📌 类型：{ntype}", _SEP, body, _SEP]
    return "\n".join(lines)


def send_text(url: str, text: str, timeout: int = DEFAULT_TIMEOUT) -> tuple[bool, str]:
    """发一条纯文本到企业微信 webhook。

    返回 (ok, detail)：
      - ok=True  已送达
      - ok=False 未送达（空内容 / 网络失败 / 企业微信返回非 0 errcode）
    """
    content = md_to_text(text).strip()
    if not content:
        return False, "空内容"
    # 按字节截断（UTF-8 边界安全）：CJK 3 字节/字，字符数截断会超企业微信上限
    if utf8_bytes(content) > MAX_CONTENT_BYTES:
        budget = MAX_CONTENT_BYTES - utf8_bytes(_TRUNCATE_MARKER)
        truncated = content.encode("utf-8")[:budget]
        content = truncated.decode("utf-8", errors="ignore") + _TRUNCATE_MARKER

    payload = json.dumps(
        {"msgtype": "text", "text": {"content": content}}, ensure_ascii=False
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = json.loads(r.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as e:
        return False, f"HTTP {e.code}"
    except Exception as e:
        return False, str(e)[:120]

    errcode = body.get("errcode", -1)
    if errcode == 0:
        return True, "ok"
    return False, f"errcode={errcode} {body.get('errmsg', '')}"
