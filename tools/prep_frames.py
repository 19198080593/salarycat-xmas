"""把上游 GIF 拆成雪碧图 + 逐帧头顶锚点（圣诞帽定位用）。

用法: python tools/prep_frames.py
输出: build/<key>.png 雪碧图, build/meta.json 帧信息与锚点
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from PIL import Image, ImageSequence

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "assets"
OUT = ROOT / "build"

MAX_SHEET_WIDTH = 2400

# key -> (源文件, 目标宽度, 锚点模式)
#   "auto"  : 自动检测透明内容顶部（单头）
#   "multi" : 按列聚类检测多个头（并排多只）
#   固定比例 : 整幅不透明背景时手工指定 (x比例, y比例, 帽宽比例)
JOBS: dict[str, tuple[str, int, object]] = {
    "cat": ("cat.GIF", 168, "auto"),
    "maltese": ("maltese.gif", 200, "multi"),
    "kuromi": ("kuromi-1-8.gif", 220, (0.50, 0.20, 0.30)),
}


def load_frames(path: Path) -> list[Image.Image]:
    with Image.open(path) as image:
        return [f.convert("RGBA").copy() for f in ImageSequence.Iterator(image)]


def union_bbox(frames: list[Image.Image]) -> tuple[int, int, int, int]:
    boxes = [f.getchannel("A").getbbox() for f in frames]
    boxes = [b for b in boxes if b]
    if not boxes:
        return (0, 0, frames[0].width, frames[0].height)
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


def _column_clusters(alpha: Image.Image, box, band_ratio: float, gap: int = 6):
    left, top, right, bottom = box
    band_h = max(2, int((bottom - top) * band_ratio))
    px = alpha.load()
    clusters: list[list[int]] = []
    cur: list[int] | None = None
    empty = 0
    for x in range(left, right):
        filled = any(px[x, y] > 128 for y in range(top, top + band_h))
        if filled:
            if cur is None:
                cur = [x, x]
            else:
                cur[1] = x
            empty = 0
        elif cur is not None:
            empty += 1
            if empty > gap:
                clusters.append(cur)
                cur = None
    if cur is not None:
        clusters.append(cur)
    return [c for c in clusters if c[1] - c[0] >= 12]


def _cluster_top(alpha: Image.Image, box, cluster, band_ratio: float) -> float:
    left, top, right, bottom = box
    width, height = alpha.size
    band_h = max(2, int((bottom - top) * band_ratio))
    px = alpha.load()
    total = 0.0
    sum_x = 0.0
    min_y = None
    x0 = max(0, cluster[0])
    x1 = min(width - 1, cluster[1])  # bbox 的 right 是开区间，需夹紧
    for y in range(max(0, top), min(height, top + band_h)):
        for x in range(x0, x1 + 1):
            if px[x, y] > 128:
                total += 1
                sum_x += x
                if min_y is None or y < min_y:
                    min_y = y
    if not total:
        return (x0 + x1) / 2, top
    return sum_x / total, (min_y if min_y is not None else top)


def head_anchors(frame: Image.Image, mode) -> list[dict[str, float]]:
    w, h = frame.size
    if isinstance(mode, tuple):
        fx, fy, fw = mode
        return [{"x": w * fx, "y": h * fy, "w": w * fw}]

    alpha = frame.getchannel("A")
    box = alpha.getbbox()
    if box is None:
        return [{"x": w / 2, "y": 0.0, "w": w * 0.4}]

    band = 0.35 if mode == "multi" else 0.22
    if mode == "multi":
        clusters = _column_clusters(alpha, box, band)
        if len(clusters) >= 2:
            out = []
            for c in clusters:
                cx, ty = _cluster_top(alpha, box, c, band)
                out.append({"x": cx, "y": float(ty), "w": float(c[1] - c[0])})
            return out

    cx, ty = _cluster_top(alpha, box, (box[0], box[2]), 0.22)
    return [{"x": cx, "y": float(ty), "w": float(box[2] - box[0])}]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    meta: dict[str, dict] = {}

    for key, (src_name, target_w, mode) in JOBS.items():
        src = SRC / src_name
        frames = load_frames(src)
        box = union_bbox(frames)
        cropped = [f.crop(box) for f in frames]
        cw, ch = cropped[0].size
        tw = target_w
        th = max(2, int(round(ch * (tw / cw) / 2)) * 2)  # 半块渲染需偶数高度

        resized = [f.resize((tw, th), Image.Resampling.NEAREST) for f in cropped]
        n = len(resized)
        cols = max(1, min(n, MAX_SHEET_WIDTH // tw))
        rows = math.ceil(n / cols)
        sheet = Image.new("RGBA", (cols * tw, rows * th), (0, 0, 0, 0))
        for i, f in enumerate(resized):
            sheet.paste(f, ((i % cols) * tw, (i // cols) * th))
        sheet.save(OUT / f"{key}.png", optimize=True)

        sx, sy = tw / cw, th / ch
        anchors = [
            [
                {"x": round(a["x"] * sx, 2), "y": round(a["y"] * sy, 2),
                 "w": round(a["w"] * sx, 2)}
                for a in head_anchors(f, mode)
            ]
            for f in cropped
        ]

        with Image.open(src) as im:
            durations = []
            for i in range(im.n_frames):
                im.seek(i)
                durations.append(im.info.get("duration", 80) or 80)

        meta[key] = {
            "w": tw, "h": th, "cols": cols, "rows": rows, "frames": n,
            "durations": durations, "anchors": anchors,
        }
        print(f"{key}: {n} frames {tw}x{th} sheet {sheet.size} "
              f"({(OUT / f'{key}.png').stat().st_size // 1024} KB) "
              f"anchors/frame={len(anchors[0])}")

    (OUT / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    print("meta written")


if __name__ == "__main__":
    main()
