"""mitmproxy 抓包插件：把请求/响应按 JSONL 落盘，便于分析天猫精灵 App 的登录与 IoT 调用。

用法：
    mitmdump -s capture_addon.py -p 8080 --set outfile=<jsonl 路径>

只做记录，不改包。大体积二进制体只记长度与哈希。
"""
import base64
import hashlib
import json
import os
import time
from typing import Any, Optional

from mitmproxy import ctx, http

MAX_TEXT = 60000
TEXTUAL = (
    "json",
    "javascript",
    "text",
    "xml",
    "x-www-form-urlencoded",
    "html",
)


def _is_textual(ct: str) -> bool:
    ct = (ct or "").lower()
    return any(t in ct for t in TEXTUAL)


def _body_repr(message: http.Message) -> Any:
    raw = message.get_content(strict=False)
    if raw is None:
        return None
    ct = message.headers.get("content-type", "")
    if _is_textual(ct) or len(raw) <= 4096:
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            return {"len": len(raw), "sha1": hashlib.sha1(raw).hexdigest(), "b64": base64.b64encode(raw[:2048]).decode()}
        if len(text) > MAX_TEXT:
            return text[:MAX_TEXT] + f"...<truncated {len(text) - MAX_TEXT}>"
        return text
    return {"len": len(raw), "sha1": hashlib.sha1(raw).hexdigest()}


class Recorder:
    def __init__(self) -> None:
        self.path: Optional[str] = None
        self.fh = None

    def load(self, loader):
        loader.add_option("outfile", str, "flows.jsonl", "JSONL 输出路径")

    def running(self):
        self.path = ctx.options.outfile
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        self.fh = open(self.path, "a", encoding="utf-8")

    def done(self):
        if self.fh:
            self.fh.close()

    def response(self, flow: http.HTTPFlow):
        rec = {
            "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
            "method": flow.request.method,
            "url": flow.request.pretty_url,
            "host": flow.request.host,
            "req_headers": dict(flow.request.headers),
            "req_body": _body_repr(flow.request),
            "status": flow.response.status_code if flow.response else None,
            "resp_headers": dict(flow.response.headers) if flow.response else {},
            "resp_body": _body_repr(flow.response) if flow.response else None,
        }
        self.fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        self.fh.flush()
        ctx.log.info(f"[capture] {rec['method']} {flow.request.host}{flow.request.path.split('?')[0]} -> {rec['status']}")


addons = [Recorder()]
