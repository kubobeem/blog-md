#!/usr/bin/env python3
"""記事ごとのOGP画像を生成: タイトル大きく、日々のメモ小さく、kubobeem.techだけ。"""
import json, os
from PIL import Image, ImageDraw, ImageFont

BASE = os.path.dirname(os.path.abspath(__file__))
BOLD = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
REG = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
W, H = 1200, 630
BG, INK, SUB, BLUE = (247, 245, 240), (17, 17, 17), (110, 105, 98), (47, 95, 163)

def font(path, size):
    return ImageFont.truetype(path, size, index=0)

def wrap(draw, text, f, max_w):
    lines, cur = [], ""
    for ch in text:
        if draw.textlength(cur + ch, font=f) > max_w and cur:
            lines.append(cur); cur = ch
        else:
            cur += ch
    if cur: lines.append(cur)
    return lines

def make(title, out):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 10], fill=INK)
    x = 84
    d.text((x, 64), "日々のメモ", font=font(REG, 34), fill=SUB)
    # タイトル: 行数に応じてサイズ調整
    for size in (88, 76, 64, 54):
        f = font(BOLD, size)
        lines = wrap(d, title, f, W - x * 2)
        if len(lines) <= 3:
            break
    y = 150
    for ln in lines[:3]:
        d.text((x, y), ln, font=f, fill=INK)
        y += int(size * 1.35)
    domain_f = font(BOLD, 40)
    domain_w = d.textlength("kubobeem.tech", font=domain_f)
    d.text((W - x - domain_w, H - 96), "kubobeem.tech", font=domain_f, fill=BLUE)
    img.save(out, optimize=True)

def main():
    items = json.load(open(os.path.join(BASE, "posts.json"), encoding="utf-8"))
    os.makedirs(os.path.join(BASE, "images", "og"), exist_ok=True)
    for it in items:
        slug = os.path.splitext(os.path.basename(it["file"]))[0]
        make(it["title"], os.path.join(BASE, "images", "og", slug + ".png"))
    print(f"og images: {len(items)}")

if __name__ == "__main__":
    main()
