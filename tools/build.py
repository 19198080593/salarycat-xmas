"""把模板 + 雪碧图 + 音乐打成单文件 index.html（可直接发给别人，手机浏览器打开）。

用法:
    python tools/prep_frames.py     # 先生成 build/ 下的雪碧图和 meta.json
    python tools/build.py           # 再生成 index.html
"""
from __future__ import annotations

import base64
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "index.template.html"
BUILD = ROOT / "build"
ASSETS = ROOT / "assets"
OUT = ROOT / "index.html"

MUSIC_SRC = ASSETS / "music.mp3"
MUSIC_WEB = BUILD / "music_web.mp3"
MUSIC_BITRATE = "112k"


def b64(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("ascii")


def ensure_music() -> Path:
    """用 ffmpeg 压一版网页用的 mp3；没有 ffmpeg 就直接用原文件。"""
    if MUSIC_WEB.exists() and MUSIC_WEB.stat().st_mtime >= MUSIC_SRC.stat().st_mtime:
        return MUSIC_WEB
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(MUSIC_SRC),
             "-codec:a", "libmp3lame", "-b:a", MUSIC_BITRATE, str(MUSIC_WEB)],
            check=True,
        )
        return MUSIC_WEB
    except (FileNotFoundError, subprocess.CalledProcessError) as exc:
        print(f"[warn] ffmpeg 压缩失败（{exc}），直接使用原 mp3")
        return MUSIC_SRC


def main() -> int:
    if not (BUILD / "meta.json").exists():
        print("缺少 build/meta.json，请先运行 python tools/prep_frames.py")
        return 1

    meta = json.loads((BUILD / "meta.json").read_text(encoding="utf-8"))
    sheets = {key: "data:image/png;base64," + b64(BUILD / f"{key}.png") for key in meta}

    music_path = ensure_music()
    music = "data:audio/mpeg;base64," + b64(music_path)

    assets_js = (
        "window.__META__ = " + json.dumps(meta, ensure_ascii=False, separators=(",", ":")) + ";\n"
        "window.__SHEETS__ = " + json.dumps(sheets, separators=(",", ":")) + ";\n"
        "window.__MUSIC__ = " + json.dumps(music) + ";"
    )

    html = SRC.read_text(encoding="utf-8")
    if "/*__ASSETS__*/" not in html:
        print("模板缺少 /*__ASSETS__*/ 占位符")
        return 1
    html = html.replace("/*__ASSETS__*/", assets_js)
    OUT.write_text(html, encoding="utf-8")

    size = OUT.stat().st_size / 1024 / 1024
    print(f"index.html 已生成: {size:.2f} MB  (music={music_path.name}, "
          f"sheets={', '.join(meta)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
