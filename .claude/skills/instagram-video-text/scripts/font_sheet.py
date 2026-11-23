"""Render a catalogue image of every bundled font, so the user can pick one.

    python3 font_sheet.py out.png ["Sample text"]
"""
import sys
from PIL import Image, ImageDraw
from fonts import FONTS, load_font, COLORS

out = sys.argv[1] if len(sys.argv) > 1 else "font-sheet.png"
sample = sys.argv[2] if len(sys.argv) > 2 else "Get results fast!"

ROW, W, PAD = 170, 1600, 50
H = 190 + ROW * len(FONTS)
img = Image.new("RGB", (W, H), (18, 18, 22))
d = ImageDraw.Draw(img)
title = load_font("poppins", 56, "SemiBold")
small = load_font("poppins", 26, "Medium")
d.text((PAD, 50), "Instagram-style video fonts", font=title, fill="white")
d.text((PAD, 125), "All free (SIL Open Font License). Lookalikes, not Instagram's own font files.",
       font=small, fill=(170, 170, 180))
accents = ["yellow", "pink", "cyan", "green", "orange", "purple"]
for i, (key, info) in enumerate(FONTS.items()):
    y = 190 + i * ROW
    d.rounded_rectangle([PAD - 20, y, W - PAD + 20, y + ROW - 20], 24, fill=(32, 32, 40))
    d.text((PAD, y + 22), f"{i + 1}. {info['name']}", font=load_font("poppins", 32, "SemiBold"),
           fill="white")
    d.text((PAD, y + 68), f"Like IG: {info['ig']}", font=small, fill=COLORS[accents[i % len(accents)]])
    d.text((PAD, y + 104), info["use"], font=small, fill=(150, 150, 160))
    size = 84 if key in ("anton", "bebasneue") else 66
    d.text((700, y + (ROW - 20) // 2), sample, font=load_font(key, size), fill="white", anchor="lm")
img.save(out)
print(out, img.size)
