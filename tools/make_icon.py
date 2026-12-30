"""把品牌图片处理成 Home Assistant 集成图标/Logo（标准尺寸、透明底、方形居中）.

用法::

    python tools/make_icon.py <原始图片>

产出（均写入 custom_components/tmall_genie/brand/，另存一份仓库根 icon.png 给 HACS）：

* icon.png      256×256 图标（只取标识图形，不含文字）
* icon@2x.png   512×512
* logo.png      256×256 完整标志（图形 + 文字）
* logo@2x.png   512×512
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
BRAND_DIR = ROOT / "custom_components" / "tmall_genie" / "brand"

WHITE_THRESHOLD = 240  # 三通道都 >= 该值视为背景白
ICON_RATIO = 0.82      # 图标主体占画布比例（留出安全边距）
LOGO_RATIO = 0.90      # 完整标志占画布比例


def remove_white(image: Image.Image, threshold: int = WHITE_THRESHOLD) -> Image.Image:
    """把白底转成透明底（抗锯齿边缘做渐变，避免出现白边）."""
    image = image.convert("RGBA")
    pixels = image.load()
    width, height = image.size
    for y in range(height):
        for x in range(width):
            r, g, b, a = pixels[x, y]
            if a == 0:
                continue
            if r >= threshold and g >= threshold and b >= threshold:
                pixels[x, y] = (r, g, b, 0)
            else:
                # 越接近白色越透明，保留抗锯齿的灰度过渡
                dist = max(255 - r, 255 - g, 255 - b)
                if dist < 255 - threshold + 15:
                    alpha = int(a * min(1.0, dist / 30))
                    pixels[x, y] = (r, g, b, alpha)
    return image


def content_bbox(image: Image.Image) -> tuple[int, int, int, int]:
    bbox = image.getchannel("A").getbbox()
    if bbox is None:
        raise SystemExit("图片里没有可用的非白内容")
    return bbox


def split_mark_and_text(image: Image.Image) -> tuple[Image.Image, Image.Image]:
    """按空白行把「标识图形」和「文字」切开."""
    alpha = image.getchannel("A")
    width, height = image.size
    rows = []
    for y in range(height):
        row = alpha.crop((0, y, width, y + 1))
        rows.append(row.getbbox() is not None)

    # 找到中间最长的空白带
    best_gap = (0, 0, 0)  # (长度, 起始, 结束)
    start = None
    for y, filled in enumerate(rows + [True]):
        if not filled and start is None:
            start = y
        elif filled and start is not None:
            if y - start > best_gap[0]:
                best_gap = (y - start, start, y)
            start = None
    if best_gap[0] < max(4, height // 40):
        raise SystemExit("找不到图形与文字之间的空白带")

    _, gap_start, gap_end = best_gap
    mark = image.crop((0, 0, width, gap_start))
    text = image.crop((0, gap_end, width, height))
    return _tight(mark), _tight(text)


def _tight(image: Image.Image) -> Image.Image:
    bbox = content_bbox(image)
    return image.crop(bbox)


def fit_square(content: Image.Image, size: int, ratio: float) -> Image.Image:
    """把内容等比缩放后居中放到透明方形画布上."""
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    target = int(size * ratio)
    ratio_scale = min(target / content.width, target / content.height)
    new_size = (max(1, round(content.width * ratio_scale)), max(1, round(content.height * ratio_scale)))
    resized = content.resize(new_size, Image.LANCZOS)
    canvas.alpha_composite(
        resized, ((size - new_size[0]) // 2, (size - new_size[1]) // 2)
    )
    return canvas


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    source = Path(argv[1])
    if not source.is_file():
        print(f"找不到文件：{source}")
        return 2

    original = Image.open(source)
    print(f"原图：{source.name} {original.size[0]}×{original.size[1]} {original.mode}")

    transparent = remove_white(original)
    mark, text = split_mark_and_text(transparent)
    print(f"标识图形：{mark.width}×{mark.height}；文字：{text.width}×{text.height}")

    lockup = transparent.crop(content_bbox(transparent))

    BRAND_DIR.mkdir(parents=True, exist_ok=True)
    outputs = {
        "icon.png": fit_square(mark, 256, ICON_RATIO),
        "icon@2x.png": fit_square(mark, 512, ICON_RATIO),
        "logo.png": fit_square(lockup, 256, LOGO_RATIO),
        "logo@2x.png": fit_square(lockup, 512, LOGO_RATIO),
    }
    for name, image in outputs.items():
        path = BRAND_DIR / name
        image.save(path, "PNG", optimize=True)
        print(f"  -> {path.relative_to(ROOT)} {image.width}×{image.height} {path.stat().st_size / 1024:.1f} KB")

    # HACS 从仓库根目录读图标
    root_icon = ROOT / "icon.png"
    outputs["icon.png"].save(root_icon, "PNG", optimize=True)
    print(f"  -> icon.png（仓库根，HACS 用）{root_icon.stat().st_size / 1024:.1f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
