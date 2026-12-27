#!/usr/bin/env python3
"""Draw the app icon (original artwork: 90-of-180 day ring) and write PNGs. Usage: make_icons.py OUTDIR"""
import sys, os
from PIL import Image, ImageDraw, ImageFont

BLUE, DEEP, WHITE, ORANGE = (37, 99, 235), (29, 78, 216), (255, 255, 255), (249, 115, 22)
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def draw(size, maskable=False):
    S = 1024
    im = Image.new("RGBA", (S, S), BLUE if maskable else (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if not maskable:
        d.rounded_rectangle((0, 0, S - 1, S - 1), radius=int(S * .22), fill=BLUE)
    k = .74 if maskable else 1.0                       # maskable: keep art inside the 80% safe zone
    c, R, w = S / 2, S * .33 * k, S * .075 * k
    box = (c - R, c - R, c + R, c + R)
    d.arc(box, 0, 360, fill=(150, 183, 248), width=int(w))            # 180-day ring
    d.arc(box, -90, 90, fill=ORANGE, width=int(w))                        # 90 used
    try:
        f = ImageFont.truetype(FONT, int(S * .27 * k))
        d.text((c, c - S * .01 * k), "90", font=f, fill=WHITE, anchor="mm")
        f2 = ImageFont.truetype(FONT, int(S * .075 * k))
        d.text((c, c + S * .17 * k), "OF 180", font=f2, fill=(219, 234, 254), anchor="mm")
    except OSError:
        pass
    return im.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    out = sys.argv[1]; os.makedirs(out, exist_ok=True)
    for name, size, mk in [("icon-192.png", 192, False), ("icon-512.png", 512, False),
                           ("icon-maskable-512.png", 512, True), ("apple-touch-icon.png", 180, True),
                           ("favicon-32.png", 32, False)]:
        draw(size, mk).save(os.path.join(out, name), optimize=True)
    print("icons ->", out)
