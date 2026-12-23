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
#   "body"  : 跳过头顶上方零散飘动的小元素，只认主体顶部
#   "fur"   : 按发色追踪头顶，避开飘动的爱心等非头发元素
#   固定比例 : 整幅不透明背景时手工指定 (x比例, y比例, 帽宽比例)
JOBS: dict[str, tuple[str, int, object]] = {
    "cat": ("cat.GIF", 168, "auto"),
    "maltese": ("maltese.gif", 200, "multi"),
    "kuromi": ("kuromi-1-8.gif", 220, (0.50, 0.20, 0.30)),
    "love": ("love.gif", 190, "fur"),    # 头顶有飘动的爱心，按发色追踪头部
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


def _body_top(alpha: Image.Image):
    """从底往上找主体顶部：跳过零散飘动的小元素（如爱心）。

    做法：逐行统计不透明像素数，取「达到最大行像素数 25%」的第一行作为头顶。
    """
    w, h = alpha.size
    px = alpha.load()
    rows = []
    for y in range(h):
        c = 0
        for x in range(w):
            if px[x, y] > 128:
                c += 1
        rows.append(c)
    peak = max(rows) if rows else 0
    if not peak:
        return None
    thresh = peak * 0.25
    top = next((y for y in range(h) if rows[y] >= thresh), 0)
    # 头顶那一段的横向质心
    band = max(2, int((h - top) * 0.22))
    total = 0.0
    sum_x = 0.0
    left, right = w, -1
    for y in range(top, min(h, top + band)):
        for x in range(w):
            if px[x, y] > 128:
                total += 1
                sum_x += x
                left = min(left, x)
                right = max(right, x)
    if not total:
        return None
    return {"x": sum_x / total, "y": float(top), "w": float(right - left + 1)}


def _fur_top(frame: Image.Image):
    """按发色追踪头顶：避开飘动的爱心（红/粉）和白色身体，只认棕色头发。

    爱心版动作幅度大（举手、跳起），头顶位置逐帧变化是真实动作，帽子跟随即可。
    """
    w, h = frame.size
    px = frame.load()
    xs: list[int] = []
    ys: list[int] = []
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a > 128 and 150 < r < 235 and 120 < g < 200 and 90 < b < 170 and (r - b) > 40:
                xs.append(x)
                ys.append(y)
    if len(ys) < 50:
        return None
    top = min(ys)
    span = max(ys) - top
    band = max(4, int(span * 0.25))
    sel = [xs[i] for i in range(len(ys)) if ys[i] < top + band]
    left, right = min(sel), max(sel)
    return {"x": sum(sel) / len(sel), "y": float(top), "w": float(right - left + 1)}


def head_anchors(frame: Image.Image, mode) -> list[dict[str, float]]:
    w, h = frame.size
    if mode == "fur":
        found = _fur_top(frame)
        return [found] if found else [{"x": w / 2, "y": 0.0, "w": w * 0.4}]
    if mode == "body":
        found = _body_top(frame.getchannel("A"))
        return [found] if found else [{"x": w / 2, "y": 0.0, "w": w * 0.4}]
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
