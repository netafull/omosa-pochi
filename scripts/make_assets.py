#!/usr/bin/env python3
"""食べ物の重さポチのアイコン・OGP画像を static/assets/ に書き出す(生成時に docs/assets/ へ写される)。

ポチシリーズ共通の「押しボタンのP」(pochi-branding の icon_svg.icon() と同じ寸法: 64マスの viewBox で
large は 半径28・中心y29.5・厚み6、small は 半径30・中心y31・厚み3)を、サイトの色(config.json の site_accent)で描く。
pochi-branding はマサトの Mac にしか無く、Pの書体(Fredoka)もこの環境に無いので、Pは丸い線の図形で描いている。
OGP の文字は Noto Sans CJK JP Bold(--font で指定)。

実行: python3 scripts/make_assets.py [--font /path/to/NotoSansCJKjp-Bold.otf]
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "static" / "assets"
CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
DEFAULT_FONT = Path.home() / "workspace/proactivity/nmeson-notice/fonts/NotoSansCJKjp-Bold.otf"

OGP_BG = "#F6F5F1"
OGP_TEXT = "#1F1D1B"
OGP_SUB = "#55504B"
OGP_TAGLINE = "コンビニ・チェーン店のメニューを実際に量った重さで比べる"
SS = 8  # 縁をなめらかにするための拡大率


def hex_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def shade(rgb, k: float):
    return tuple(max(0, min(255, round(c * k))) for c in rgb)


def tint(rgb, k: float):
    """白に寄せる(k=0.85 なら85%白)。"""
    return tuple(round(c + (255 - c) * k) for c in rgb)


def draw_button(size: int, color: str, variant: str = "large", square_bg=None) -> Image.Image:
    """押しボタンのP。size×size の RGBA(square_bg があれば全面を塗り、ボタンを80%に縮めて中央に置く)。"""
    W = size * SS
    u = W / 64  # 64マスの1マス
    face = hex_rgb(color)
    rim = shade(face, 0.68)
    img = Image.new("RGBA", (W, W), square_bg + (255,) if square_bg else (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if square_bg:
        off, sc = 6.4, 0.8
    else:
        off, sc = 0.0, 1.0

    def P(x, y):  # 64マスの座標 → 画素
        return ((off + x * sc) * u, (off + y * sc) * u)

    if variant == "small":
        r, top, depth = 30, 31, 3
        gloss = (8.5, 24, 19, 10, 25, 4.4, 0.7)
    else:
        r, top, depth = 28, 29.5, 6
        gloss = (13.5, 22, 25, 10.5, 21, 3.6, 0.55)
    R = r * sc * u
    cx, cy = P(32, top)
    _, cy2 = P(32, top + depth)
    d.ellipse((cx - R, cy2 - R, cx + R, cy2 + R), fill=rim)
    d.ellipse((cx - R, cy - R, cx + R, cy + R), fill=face)

    # つや(左上の白い弧)。元の SVG の弧はボタンと同心(半径21/25)。半透明なので別レイヤーで重ねる
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    x0, y0, x1, y1, _ar, sw, op = gloss
    gcx, gcy = P(32, top)
    p0, p1 = P(x0, y0), P(x1, y1)
    a0 = math.degrees(math.atan2(p0[1] - gcy, p0[0] - gcx))
    a1 = math.degrees(math.atan2(p1[1] - gcy, p1[0] - gcx))
    gr = math.dist(p0, (gcx, gcy))
    w = max(1, round(sw * sc * u))
    rgba = (255, 255, 255, round(255 * op))
    ro = gr + w / 2  # Pillow の arc は外周から内側へ太さを取る
    ld.arc((gcx - ro, gcy - ro, gcx + ro, gcy + ro), a0, a1, fill=rgba, width=w)
    for a in (a0, a1):  # 丸い端(弧の線の中心に置く)
        px, py = gcx + gr * math.cos(math.radians(a)), gcy + gr * math.sin(math.radians(a))
        ld.ellipse((px - w / 2, py - w / 2, px + w / 2, py + w / 2), fill=rgba)
    img = Image.alpha_composite(img, layer)
    d = ImageDraw.Draw(img)

    # P(丸い端の太線で、縦棒＋上の輪)。元の文字の位置(large は x33.6・y30.5)を中心に置く
    k = (44 if variant == "small" else 42) / 42
    tx, ty = (33.5, 32) if variant == "small" else (33.6, 30.5)
    s_ = 7.8 * k                       # 線の太さ
    stem_x = tx - 5.2 * k              # 縦棒の線の中心
    y_top, y_bot = ty - 10.5 * k, ty + 10.5 * k
    br = 6.2 * k                         # 輪の半径(線の中心)
    xb = stem_x + 4.4 * k                # 輪の半円の中心x
    bcy = y_top + br
    white = (255, 255, 255, 255)
    wpx = s_ * sc * u

    def cap(x, y):
        cx_, cy_ = P(x, y)
        d.ellipse((cx_ - wpx / 2, cy_ - wpx / 2, cx_ + wpx / 2, cy_ + wpx / 2), fill=white)

    a, b = P(stem_x, y_top), P(stem_x, y_bot)
    d.rectangle((a[0] - wpx / 2, a[1], a[0] + wpx / 2, b[1]), fill=white)
    cap(stem_x, y_top)
    cap(stem_x, y_bot)
    for yy in (y_top, y_top + 2 * br):  # 輪の上下の横線
        l, r_ = P(stem_x, yy), P(xb, yy)
        d.rectangle((l[0], l[1] - wpx / 2, r_[0], l[1] + wpx / 2), fill=white)
    ccx, ccy = P(xb, bcy)
    ro = br * sc * u + wpx / 2
    d.arc((ccx - ro, ccy - ro, ccx + ro, ccy + ro), -90, 90, fill=white, width=round(wpx))
    return img.resize((size, size), Image.LANCZOS)


def make_ogp(color: str, font_path: Path, title: str, tagline: str) -> Image.Image:
    W, H = 1200, 630
    img = Image.new("RGB", (W, H), OGP_BG)
    btn = draw_button(250, color, "large")
    img.paste(btn, (95, 180), btn)
    d = ImageDraw.Draw(img)
    f_title = ImageFont.truetype(str(font_path), 84)
    f_sub = ImageFont.truetype(str(font_path), 30)
    x = 400
    d.text((x, 300), title, font=f_title, fill=OGP_TEXT, anchor="ls")
    # 説明は1行に収まらなければ縮める
    size = 30
    while d.textlength(tagline, font=f_sub) > W - x - 50 and size > 20:
        size -= 1
        f_sub = ImageFont.truetype(str(font_path), size)
    d.text((x, 372), tagline, font=f_sub, fill=OGP_SUB, anchor="ls")
    d.rectangle((0, H - 16, W, H), fill=color)
    return img


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--font", default=str(DEFAULT_FONT))
    args = ap.parse_args(argv)
    font = Path(args.font)
    if not font.is_file():
        raise SystemExit(f"フォントがありません: {font}")
    color = CONFIG["site_accent"]
    OUT.mkdir(parents=True, exist_ok=True)
    draw_button(132, color, "large").save(OUT / "logo.png", optimize=True)
    draw_button(96, color, "small").save(OUT / "favicon.png", optimize=True)
    draw_button(180, color, "large", square_bg=tint(hex_rgb(color), 0.86)).convert("RGB").save(
        OUT / "apple-touch-icon.png", optimize=True)
    icons = [draw_button(s, color, "small") for s in (48, 32, 16)]
    icons[0].save(OUT / "favicon.ico", sizes=[(48, 48), (32, 32), (16, 16)], append_images=icons[1:])
    make_ogp(color, font, CONFIG["site_title"], OGP_TAGLINE).save(OUT / "ogp.jpg", quality=90, optimize=True)
    for p in sorted(OUT.iterdir()):
        print(p.relative_to(ROOT), p.stat().st_size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
