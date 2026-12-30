"""模拟器 UI 小工具：截图 / 导出控件树 / 按文字点击 / 输入文本。

用法（先确保 adb 连上，默认 127.0.0.1:5555）：
    python android_ui.py shot out.png
    python android_ui.py dump                 # 打印所有可见控件（text / resource-id / bounds）
    python android_ui.py click "登录"          # 按文字精确/包含匹配点击
    python android_ui.py click --id btn_login  # 按 resource-id 点击
    python android_ui.py text "13800000000"    # 向当前焦点输入文本
    python android_ui.py tap 540 1355
    python android_ui.py key BACK
    python android_ui.py wait "我的" 30        # 等待文字出现
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

ADB = r"C:\leidian\LDPlayer14\adb.exe"
SERIAL = "127.0.0.1:5555"


def adb(*args: str, timeout: int = 60) -> str:
    p = subprocess.run([ADB, "-s", SERIAL, *args], capture_output=True, timeout=timeout)
    out = p.stdout.decode("utf-8", "replace")
    err = p.stderr.decode("utf-8", "replace")
    if p.returncode != 0 and err.strip():
        sys.stderr.write(err)
    return out


def dump_nodes(retries: int = 3) -> list[dict]:
    xml = ""
    for _ in range(retries):
        adb("shell", "uiautomator dump /sdcard/ui.xml")
        xml = adb("shell", "cat /sdcard/ui.xml")
        start = xml.find("<?xml")
        if start > 0:
            xml = xml[start:]
        if xml.strip().startswith("<?xml") and "<hierarchy" in xml:
            break
        time.sleep(1.0)
    if not xml.strip():
        return []
    root = ET.fromstring(xml)
    nodes = []
    for n in root.iter("node"):
        a = n.attrib
        nodes.append(
            {
                "text": a.get("text", ""),
                "desc": a.get("content-desc", ""),
                "id": a.get("resource-id", ""),
                "cls": a.get("class", ""),
                "bounds": a.get("bounds", ""),
                "clickable": a.get("clickable") == "true",
                "checked": a.get("checked") == "true",
            }
        )
    return nodes


def center(bounds: str) -> tuple[int, int]:
    m = re.findall(r"\d+", bounds)
    if len(m) < 4:
        return (0, 0)
    x1, y1, x2, y2 = map(int, m[:4])
    return ((x1 + x2) // 2, (y1 + y2) // 2)


def find(nodes, text: str | None = None, rid: str | None = None, contains: bool = True):
    for n in nodes:
        if rid and rid not in (n["id"] or ""):
            continue
        if text:
            hay = n["text"] or n["desc"]
            if contains:
                if text not in hay:
                    continue
            elif text != hay:
                continue
        return n
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("shot")
    s.add_argument("path")

    sub.add_parser("dump")

    c = sub.add_parser("click")
    c.add_argument("text", nargs="?")
    c.add_argument("--id", dest="rid")

    t = sub.add_parser("text")
    t.add_argument("value")

    tp = sub.add_parser("tap")
    tp.add_argument("x", type=int)
    tp.add_argument("y", type=int)

    k = sub.add_parser("key")
    k.add_argument("name")

    w = sub.add_parser("wait")
    w.add_argument("text")
    w.add_argument("seconds", nargs="?", type=int, default=30)

    sw = sub.add_parser("swipe")
    sw.add_argument("x1", type=int)
    sw.add_argument("y1", type=int)
    sw.add_argument("x2", type=int)
    sw.add_argument("y2", type=int)
    sw.add_argument("ms", type=int, nargs="?", default=300)

    a = ap.parse_args()

    if a.cmd == "shot":
        for _ in range(3):
            adb("shell", "screencap -p /sdcard/_ui_tmp.png")
            out = adb("shell", "ls -l /sdcard/_ui_tmp.png")
            if " 0 " not in out:
                break
            time.sleep(1.2)
        subprocess.run([ADB, "-s", SERIAL, "pull", "/sdcard/_ui_tmp.png", a.path], check=False)
        print(a.path)
        return 0

    if a.cmd == "dump":
        for n in dump_nodes():
            if n["text"] or n["desc"] or n["clickable"]:
                print(f'{n["bounds"]:>26}  clickable={int(n["clickable"])}  id={n["id"]}  text={n["text"]!r}  desc={n["desc"]!r}')
        return 0

    if a.cmd == "click":
        nodes = dump_nodes()
        n = find(nodes, text=a.text, rid=a.rid)
        if not n:
            print("NOT FOUND", file=sys.stderr)
            for x in nodes:
                if x["text"]:
                    print(f'  {x["bounds"]} {x["text"]!r}', file=sys.stderr)
            return 2
        x, y = center(n["bounds"])
        adb("shell", f"input tap {x} {y}")
        print(f"tap {x},{y} -> {n['text'] or n['id']}")
        return 0

    if a.cmd == "text":
        # adb input text 不支持中文，中文用剪贴板方案；这里只处理 ASCII/手机号
        safe = a.value.replace(" ", "%s")
        adb("shell", f'input text "{safe}"')
        print("input", a.value)
        return 0

    if a.cmd == "tap":
        adb("shell", f"input tap {a.x} {a.y}")
        print("tap", a.x, a.y)
        return 0

    if a.cmd == "key":
        adb("shell", f"input keyevent KEYCODE_{a.name}")
        print("key", a.name)
        return 0

    if a.cmd == "wait":
        deadline = time.time() + a.seconds
        while time.time() < deadline:
            if find(dump_nodes(), text=a.text):
                print("FOUND", a.text)
                return 0
            time.sleep(2)
        print("TIMEOUT", a.text, file=sys.stderr)
        return 3

    if a.cmd == "swipe":
        adb("shell", f"input swipe {a.x1} {a.y1} {a.x2} {a.y2} {a.ms}")
        print("swipe")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
