"""Font catalogue for the instagram-video-text skill.

Every font here is free (SIL Open Font License, from Google Fonts) and is
bundled in ../fonts/<folder>/ together with its OFL.txt licence.

Usage:
    from fonts import load_font, FONTS
    f = load_font("poppins", 64)            # default weight
    f = load_font("figtree", 64, "Black")   # a named weight
"""
from pathlib import Path
from PIL import ImageFont

FONT_DIR = Path(__file__).resolve().parent.parent / "fonts"

# key -> info
#   file:    static font file, or a variable font file
#   weights: for static families, weight name -> file
#   default: weight used when none is given
#   ig:      which Instagram text style it resembles
#   use:     what it is good for in a video
FONTS = {
    "poppins": {
        "name": "Poppins", "folder": "poppins",
        "weights": {"Regular": "Poppins-Regular.ttf", "Medium": "Poppins-Medium.ttf",
                    "SemiBold": "Poppins-SemiBold.ttf", "Bold": "Poppins-Bold.ttf",
                    "ExtraBold": "Poppins-ExtraBold.ttf"},
        "default": "SemiBold",
        "ig": "Classic (closest match)",
        "use": "Default for subtitles and pop words",
    },
    "figtree": {
        "name": "Figtree", "folder": "figtree", "file": "Figtree[wght].ttf",
        "default": "Bold", "ig": "Classic (softer)", "use": "Subtitles, friendly tone",
    },
    "dmsans": {
        "name": "DM Sans", "folder": "dmsans", "file": "DMSans[opsz,wght].ttf",
        "default": "Bold", "ig": "Classic (narrower)", "use": "Subtitles with long sentences",
    },
    "nunitosans": {
        "name": "Nunito Sans", "folder": "nunitosans",
        "file": "NunitoSans[YTLC,opsz,wdth,wght].ttf",
        "default": "Bold", "ig": "Classic (rounder, softer)", "use": "Calm, friendly subtitles",
    },
    "inter": {
        "name": "Inter", "folder": "inter", "file": "Inter[opsz,wght].ttf",
        "default": "Bold", "ig": "Classic (neutral, app-like)", "use": "Clean, very readable subtitles",
    },
    "montserrat": {
        "name": "Montserrat", "folder": "montserrat", "file": "Montserrat[wght].ttf",
        "default": "ExtraBold", "ig": "Modern-ish (wide capitals)",
        "use": "ALL-CAPS headlines, bold captions",
    },
    "anton": {
        "name": "Anton", "folder": "anton", "file": "Anton-Regular.ttf",
        "default": None, "ig": "Strong (heavy, condensed)", "use": "Big punchy pop words",
    },
    "bebasneue": {
        "name": "Bebas Neue", "folder": "bebasneue", "file": "BebasNeue-Regular.ttf",
        "default": None, "ig": "Strong (tall capitals)", "use": "Gym-poster titles, numbers, reps",
    },
    "courierprime": {
        "name": "Courier Prime", "folder": "courierprime",
        "weights": {"Regular": "CourierPrime-Regular.ttf", "Bold": "CourierPrime-Bold.ttf"},
        "default": "Bold", "ig": "Typewriter", "use": "Notes, quotes, 'dear diary' style text",
    },
    "playfair": {
        "name": "Playfair Display", "folder": "playfairdisplay",
        "file": "PlayfairDisplay[wght].ttf", "italic": "PlayfairDisplay-Italic[wght].ttf",
        "default": "Bold", "ig": "Elegant / Literature (serif)", "use": "Quotes, elegant titles",
    },
    "pacifico": {
        "name": "Pacifico", "folder": "pacifico", "file": "Pacifico-Regular.ttf",
        "default": None, "ig": "Neon (script, add a glow)", "use": "Fun accent words, sign-offs",
    },
}

# Instagram-like colour palette (names usable in captions JSON)
COLORS = {
    "white": (255, 255, 255), "black": (0, 0, 0),
    "pink": (255, 48, 128), "red": (237, 73, 86), "orange": (255, 120, 0),
    "yellow": (255, 214, 0), "green": (0, 200, 110), "mint": (88, 230, 190),
    "blue": (0, 149, 246), "cyan": (0, 212, 255), "purple": (163, 85, 255),
    "magenta": (225, 48, 108),
}


def color(c):
    """Accept a palette name, '#rrggbb', or an (r, g, b) tuple."""
    if isinstance(c, (list, tuple)):
        return tuple(c)
    if isinstance(c, str) and c.startswith("#") and len(c) == 7:
        return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
    return COLORS[c]


def load_font(key, size, weight=None, italic=False):
    info = FONTS[key]
    folder = FONT_DIR / info["folder"]
    weight = weight or info["default"]
    if "weights" in info:
        return ImageFont.truetype(str(folder / info["weights"][weight]), size)
    path = info["italic"] if italic and "italic" in info else info["file"]
    font = ImageFont.truetype(str(folder / path), size)
    if weight:
        try:
            font.set_variation_by_name(weight)
        except (OSError, ValueError):
            pass  # not a variable font, or weight name missing
    return font
