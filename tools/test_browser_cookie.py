# -*- coding: utf-8 -*-
"""browser_cookie 模块的离线自测：造一个假 Firefox 库，验证读取/排序/票据时效.

用法::

    python tools\\test_browser_cookie.py
"""
from __future__ import annotations

import importlib.util
import json
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODULE = ROOT / "custom_components" / "tmall_genie" / "browser_cookie.py"

FAILED: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"  [{'OK' if ok else 'FAIL'}] {name}" + (f"  ← {detail}" if not ok and detail else ""))
    if not ok:
        FAILED.append(name)


def load():
    spec = importlib.util.spec_from_file_location("tg_browser_cookie", MODULE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def make_x5(ts: int) -> str:
    payload = {"t": ts, "s;2": "166f0b8c92137387", "aserver;3": "0|CI+hwtkGEO2wo8j5"}
    return json.dumps(payload, separators=(",", ":")).encode("utf-8").hex()


def build_fake_profile(base: Path, rows: list[tuple[str, str, str]]) -> None:
    profile = base / "Profiles" / "abc123.default-esr"
    profile.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(profile / "cookies.sqlite"))
    con.execute("CREATE TABLE moz_cookies (host TEXT, name TEXT, value TEXT)")
    con.executemany("INSERT INTO moz_cookies VALUES (?, ?, ?)", rows)
    con.commit()
    con.close()


def main() -> int:
    bc = load()
    print("== 十六进制 x5sec 解析 ==")
    now = int(time.time())
    x5 = make_x5(now - 300)
    issued = bc.x5sec_issued_at(x5)
    check("解出签发时间", issued is not None and abs(issued - (now - 300)) < 2, str(issued))
    check("5 分钟前的票算新鲜", bc.is_fresh({"x5sec": x5}))
    old = make_x5(now - 20 * 3600)
    check("20 小时前的票算过期", not bc.is_fresh({"x5sec": old}))
    check("非十六进制值不报错", bc.x5sec_issued_at("not-hex") is None)
    check("空值不报错", bc.x5sec_issued_at("") is None)

    print("== 假 Firefox 库读取 ==")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        rows = [
            (".taobao.com", "x5sec", x5),
            (".tmall.com", "cna", "XsW2I7gkGiwBASQJilXD3a21"),
            ("h5api.m.taobao.com", "_m_h5_tk", "abc_1700000000"),
            (".taobao.com", "_m_h5_tk_enc", "enc-value"),
            (".taobao.com", "cookie2", "15bcad05"),
            (".taobao.com", "unb", "22386805"),
            ("example.com", "should_be_ignored", "1"),
        ]
        build_fake_profile(base, rows)
        bc._firefox_dirs = lambda: [base / "Profiles"]  # 只读这个假目录
        bc._chromium_dirs = lambda: []
        jar, note = bc.collect_taobao_cookies()
        check("读到 x5sec", jar.get("x5sec") == x5)
        check("cna 被剔除（不参与请求）", "cna" not in jar, str(list(jar)[:3]))
        check("无关域被过滤", "should_be_ignored" not in jar)
        check("说明里带浏览器名", "Firefox" in note, note)
        order = list(jar)
        check("关键项按固定顺序排（_m_h5_tk 在最前）", order[0] == "_m_h5_tk", str(order[:3]))
        check(
            "拼串格式正确",
            bc.cookie_string(jar).startswith("_m_h5_tk=abc_1700000000; "),
            bc.cookie_string(jar)[:60],
        )
        check("describe 带分钟数", "分钟前" in bc.describe(jar, note), bc.describe(jar, note))

        # 只有 Cookie、没有票 → 说明里明确写「没有 x5sec」
        with tempfile.TemporaryDirectory() as tmp2:
            base2 = Path(tmp2)
            build_fake_profile(base2, [(".tmall.com", "cna", "XsW2I7gkGiwBASQJilXD3a21"), (".taobao.com", "unb", "1")])
            bc._firefox_dirs = lambda: [base2 / "Profiles"]
            jar2, note2 = bc.collect_taobao_cookies()
            check("无票时仍返回 Cookie", bool(jar2) and "cna" not in jar2)
            check("无票时说明提到没有 x5sec", "没有 x5sec" in bc.describe(jar2, note2), bc.describe(jar2, note2))

    print("== 读不到浏览器时安全返回 ==")
    bc._firefox_dirs = lambda: []
    bc._chromium_dirs = lambda: []
    jar3, note3 = bc.collect_taobao_cookies()
    check("没有浏览器 → 空字典", jar3 == {} and note3 == "")
    check("空结果说明是中文提示", "没在本机找到" in bc.describe(jar3, note3), bc.describe(jar3, note3))

    print()
    if FAILED:
        print(f"失败 {len(FAILED)} 项：{FAILED}")
        return 1
    print("browser_cookie 自测通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
