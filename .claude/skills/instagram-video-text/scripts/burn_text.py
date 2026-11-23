"""Burn Instagram-style subtitles and pop words into a video.

    python3 burn_text.py input.mp4 captions.json output.mp4

Each text item is drawn to a transparent PNG with Pillow (so any bundled
font, rounded colour boxes and rotation work), then ffmpeg overlays the PNGs
at their times with a quick "pop" (fade + slight scale-in).

captions.json (see ../examples/captions.json):
{
  "font": "poppins",              # key from fonts.py (default poppins)
  "subtitle_style": "box",        # "box" (coloured box per line) | "plain" (white + shadow)
  "subtitle_box": "white",        # box colour for "box" style
  "subtitle_y": 0.68,             # vertical centre, fraction of height
  "items": [
    {"type": "subtitle", "start": 0.0, "end": 2.2, "text": "This is how you get results fast",
     "highlight": {"results": "yellow", "fast": "green"}},
    {"type": "pop", "start": 0.8, "end": 2.0, "text": "Boom!", "color": "pink",
     "text_color": "white", "x": 0.5, "y": 0.35, "rotate": -6, "size": 120}
  ]
}
Sizes are in pixels for a 1080-wide video and scale with the real width.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fonts import load_font, color  # noqa: E402


def probe(path):
    out = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height", "-of", "csv=p=0", path]).decode().strip()
    w, h = out.split(",")[:2]
    return int(w), int(h)


def has_audio(path):
    out = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
        "stream=index", "-of", "csv=p=0", path]).decode().strip()
    return bool(out)


def wrap(words, font, max_w):
    """Split words into as few lines as fit max_w, then balance line widths
    so no line is left with a single dangling word."""
    sp = font.getlength(" ")
    widths = [font.getlength(w) for w in words]

    def width(i, j):
        return sum(widths[i:j]) + sp * (j - i - 1)

    n_words = len(words)
    for n_lines in range(1, n_words + 1):
        # best[j][l] = minimal max-line-width splitting words[:j] into l lines
        INF = float("inf")
        best = [[INF] * (n_lines + 1) for _ in range(n_words + 1)]
        cut = [[0] * (n_lines + 1) for _ in range(n_words + 1)]
        best[0][0] = 0
        for j in range(1, n_words + 1):
            for l in range(1, n_lines + 1):
                for i in range(l - 1, j):
                    w = width(i, j)
                    if w > max_w and j - i > 1:
                        continue
                    cand = max(best[i][l - 1], w)
                    if cand < best[j][l]:
                        best[j][l], cut[j][l] = cand, i
        if best[n_words][n_lines] < INF:
            lines, j = [], n_words
            for l in range(n_lines, 0, -1):
                i = cut[j][l]
                lines.insert(0, words[i:j])
                j = i
            return lines
    return [[w] for w in words]


def clean(word):
    return word.strip(".,!?;:\"'").lower()


def render_subtitle(item, cfg, W, k):
    font = load_font(cfg.get("font", "poppins"), int(item.get("size", 62) * k), item.get("weight"))
    style = item.get("style", cfg.get("subtitle_style", "box"))
    highlight = {key.lower(): v for key, v in item.get("highlight", {}).items()}
    lines = wrap(item["text"].split(), font, W * 0.80)
    asc = font.getbbox("Hg")
    lh = asc[3] - asc[1]
    pad_x, pad_y = int(24 * k), int(12 * k)
    gap = int(8 * k) if style == "box" else int(14 * k)
    sp = font.getlength(" ")
    row_h = lh + 2 * pad_y
    img = Image.new("RGBA", (W, row_h * len(lines) + gap * len(lines) + 20), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    box_colors = item.get("boxes") or [cfg.get("subtitle_box", "white")]
    for i, line in enumerate(lines):
        tw = sum(font.getlength(w) for w in line) + sp * (len(line) - 1)
        y = 10 + i * (row_h + gap)
        x = (W - tw) / 2
        if style == "box":
            bg = color(box_colors[i % len(box_colors)])
            default_fg = (0, 0, 0) if sum(bg) > 500 else (255, 255, 255)
            d.rounded_rectangle([x - pad_x, y, x + tw + pad_x, y + row_h], int(lh * 0.35), fill=bg)
        else:
            default_fg = (255, 255, 255)
            shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
            sd = ImageDraw.Draw(shadow)
            sx = x
            for w in line:
                sd.text((sx + 3 * k, y + pad_y - asc[1] + 4 * k), w, font=font, fill=(0, 0, 0, 170))
                sx += font.getlength(w) + sp
            img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(4 * k)))
        for w in line:
            fg = color(highlight[clean(w)]) if clean(w) in highlight else default_fg
            if style == "box" and clean(w) in highlight and sum(color(highlight[clean(w)])) > 500 \
                    and sum(color(box_colors[i % len(box_colors)])) > 500:
                fg = default_fg  # don't put a light highlight on a light box
            if style == "box":
                d.text((x, y + pad_y - asc[1]), w, font=font, fill=fg)
            else:
                d.text((x, y + pad_y - asc[1]), w, font=font, fill=fg,
                       stroke_width=max(2, int(3 * k)), stroke_fill=(0, 0, 0))
            x += font.getlength(w) + sp
    return img.crop(img.getbbox())


def render_pop(item, cfg, W, k):
    font = load_font(item.get("font", cfg.get("font", "poppins")),
                     int(item.get("size", 110) * k), item.get("weight"))
    text = item["text"]
    b = font.getbbox(text)
    tw, th = b[2] - b[0], font.getbbox("Hg")[3] - font.getbbox("Hg")[1]
    pad_x, pad_y = int(30 * k), int(16 * k)
    img = Image.new("RGBA", (int(tw + 2 * pad_x + 40), int(th + 2 * pad_y + 40)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    bg = item.get("color", "pink")
    if item.get("box", True):
        d.rounded_rectangle([20, 20, img.width - 20, img.height - 20], int(th * 0.35), fill=color(bg))
        fg = color(item.get("text_color", "white"))
        d.text((img.width / 2, img.height / 2), text, font=font, fill=fg, anchor="mm")
    else:  # coloured text with outline, no box
        d.text((img.width / 2, img.height / 2), text, font=font, fill=color(bg), anchor="mm",
               stroke_width=int(8 * k), stroke_fill=color(item.get("outline", "white")))
    if item.get("rotate"):
        img = img.rotate(item["rotate"], expand=True, resample=Image.BICUBIC)
    return img


def main(inp, captions, out):
    cfg = json.loads(Path(captions).read_text())
    W, H = probe(inp)
    k = W / 1080
    tmp = Path(tempfile.mkdtemp(prefix="igtext_"))
    inputs, filters, last = ["-i", inp], [], "[0:v]"
    for n, item in enumerate(cfg["items"], start=1):
        img = render_subtitle(item, cfg, W, k) if item["type"] == "subtitle" else render_pop(item, cfg, W, k)
        png = tmp / f"t{n}.png"
        img.save(png)
        start, end = float(item["start"]), float(item["end"])
        dur = end - start
        if item["type"] == "subtitle":
            cx, cy = 0.5, item.get("y", cfg.get("subtitle_y", 0.68))
        else:
            cx, cy = item.get("x", 0.5), item.get("y", 0.35)
        x = f"{cx * W:.1f}-overlay_w/2"
        y = f"{cy * H:.1f}-overlay_h/2"
        inputs += ["-loop", "1", "-t", f"{dur:.3f}", "-i", str(png)]
        pop = item["type"] == "pop" and item.get("animate", True)
        fx = f"[{n}:v]format=rgba,fade=t=in:st=0:d=0.12:alpha=1"
        if pop:  # scale in from 70% to 100% over 0.15s
            iw, ih = img.size
            fx += (f",scale=w='{iw}*min(1,0.7+2*t)':h='{ih}*min(1,0.7+2*t)':eval=frame")
        fx += f",setpts=PTS+{start:.3f}/TB[o{n}]"
        filters.append(fx)
        nxt = f"[v{n}]"
        filters.append(f"{last}[o{n}]overlay=x='{x}':y='{y}':eof_action=pass:"
                       f"enable='between(t,{start:.3f},{end:.3f})'{nxt}")
        last = nxt
    cmd = ["ffmpeg", "-y", *inputs, "-filter_complex", ";".join(filters), "-map", last]
    if has_audio(inp):
        cmd += ["-map", "0:a", "-c:a", "copy"]
    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", out]
    subprocess.run(cmd, check=True)
    print("wrote", out)


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
