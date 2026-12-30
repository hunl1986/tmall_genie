"""打包：把 custom_components/tmall_genie 打成可直接解压到 HA 配置目录的 zip.

用法::

    python tools/build_dist.py

输出：``dist/tmall_genie-<version>.zip``，zip 内路径为
``custom_components/tmall_genie/...``（解压到 HA 配置目录即可）。
"""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "custom_components" / "tmall_genie"
DIST = ROOT / "dist"

EXCLUDE_DIRS = {"__pycache__"}
EXCLUDE_SUFFIXES = {".pyc", ".pyo", ".log"}


def main() -> int:
    manifest = json.loads((PKG / "manifest.json").read_text(encoding="utf-8"))
    version = manifest["version"]
    DIST.mkdir(exist_ok=True)
    target = DIST / f"tmall_genie-{version}.zip"

    files = [
        path
        for path in sorted(PKG.rglob("*"))
        if path.is_file()
        and not EXCLUDE_DIRS & set(path.parts)
        and path.suffix not in EXCLUDE_SUFFIXES
    ]
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in files:
            zf.write(path, Path("custom_components") / "tmall_genie" / path.relative_to(PKG))

    print(f"已打包 {target}（{len(files)} 个文件，{target.stat().st_size / 1024:.1f} KB）")
    for path in files:
        print(f"  + custom_components/tmall_genie/{path.relative_to(PKG)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
