---
name: instagram-video-text
description: >
  Add Instagram-style subtitles and colourful "pop" words to a video (Reels,
  Stories, TikTok, Shorts) using a bundled library of 11 free fonts that look
  like Instagram's own text styles (Classic, Strong, Modern, Typewriter,
  Elegant, Neon). Use when the user wants captions, subtitles, text overlays,
  pop-up words or "Instagram fonts" on a video, asks which Instagram-like font
  to use, or wants to see the font options. Includes a font catalogue image
  generator and an ffmpeg-based script that burns the text into the video.
license: Fonts are SIL Open Font License 1.1 (see fonts/*/OFL.txt)
---

# Instagram-style video text

Burns subtitles and pop words into a video with fonts that look like
Instagram's built-in text styles.

## Important facts to tell the user

- Instagram's real fonts (Instagram Sans for "Classic", plus Strong, Modern,
  Typewriter and the rest) are built into the app. Instagram has never
  released the font files, and unofficial copies online are "personal use"
  at best. **Don't download or use them.** Use the bundled lookalikes.
- Every bundled font is free under the SIL Open Font License, so it can be
  used in business and commercial videos. Each licence is in `fonts/<family>/OFL.txt`.
- These are lookalikes, not exact matches. Say so; don't claim they *are*
  Instagram's fonts.

## The fonts

| # | Key | Font | Looks like Instagram's… | Best for |
|---|-----|------|-------------------------|----------|
| 1 | `poppins` | Poppins | **Classic**, closest free match to Instagram Sans | **Default** for subtitles and pop words |
| 2 | `figtree` | Figtree | Classic, softer | Friendly subtitles |
| 3 | `dmsans` | DM Sans | Classic, narrower | Long sentences |
| 4 | `nunitosans` | Nunito Sans | Classic, rounder | Calm, friendly tone |
| 5 | `inter` | Inter | Classic, neutral, app-like | Very readable subtitles |
| 6 | `montserrat` | Montserrat | Modern-ish, wide capitals | ALL-CAPS headlines |
| 7 | `anton` | Anton | **Strong**, heavy and condensed | Big punchy pop words |
| 8 | `bebasneue` | Bebas Neue | Strong, tall capitals | Gym-poster titles, numbers, reps |
| 9 | `courierprime` | Courier Prime | **Typewriter** | Notes, quotes |
| 10 | `playfair` | Playfair Display | **Elegant / Literature** (serif) | Quotes, elegant titles |
| 11 | `pacifico` | Pacifico | **Neon** (script) | Fun accent words, sign-offs |

The mapping to Instagram styles is a "similar feel" judgement, not an
official equivalence. Weights for each font are in `scripts/fonts.py`.

**The user's preference:** simple fonts that feel like the Instagram app.
Default to **Poppins** and only use the others when asked or for a specific
accent, such as Anton for a punchy pop word.

## Workflow

1. **Show the options.** If the user hasn't picked a font, render the catalogue
   and send it as an image:
   ```bash
   python3 scripts/font_sheet.py /path/to/scratchpad/font-sheet.png "Sample text"
   ```
2. **Get the video.** It usually comes from Google Drive (download it with the
   Drive connector) or as a chat upload. Check it with
   `ffprobe -v error -show_entries stream=width,height,duration -of csv=p=0 in.mp4`.
3. **Write the subtitles.** Ask the user for the script, or transcribe the
   speech if a transcription tool is available. Keep each subtitle to about
   3–7 words and 1–2.5 seconds on screen. Ask which words should pop.
4. **Write `captions.json`.** Use `examples/captions.json` as the template.
5. **Burn it in:**
   ```bash
   python3 scripts/burn_text.py in.mp4 captions.json out.mp4
   ```
6. **Check before sending.** Grab 2–3 frames
   (`ffmpeg -ss 1.5 -i out.mp4 -frames:v 1 frame.png`), look at them, then send
   the frames and the video to the user.

## captions.json reference

```json
{
  "font": "poppins",
  "subtitle_style": "box",
  "subtitle_box": "white",
  "subtitle_y": 0.68,
  "items": [
    {"type": "subtitle", "start": 0.0, "end": 2.0,
     "text": "This is how you get results fast",
     "highlight": {"results": "blue", "fast": "green"}},
    {"type": "pop", "start": 0.6, "end": 2.0, "text": "Boom!",
     "color": "pink", "rotate": -6, "y": 0.32}
  ]
}
```

**Top level:** `font` (key from the table), `subtitle_style` (`"box"` for a
coloured rounded box behind each line, like Instagram's highlight button, or
`"plain"` for white text with a thin outline and shadow), `subtitle_box` (box
colour), `subtitle_y` (vertical centre as a fraction of the height).

**Subtitle items:** `start`, `end` (seconds), `text`, plus these optional fields:
- `highlight`: word to colour
- `style`: overrides the top-level style
- `boxes`: list of box colours per line
- `size`: font size, default 62
- `weight`: font weight
- `y`: vertical position

**Pop items:** `start`, `end`, `text`, plus these optional fields:
- `color`: box colour, or the text colour when `"box": false`
- `text_color`: text colour inside the box
- `box`: `true` by default; `false` draws outlined coloured text with no box
- `outline`: outline colour when there's no box
- `font`: a different font for this word, such as `"anton"`
- `size`: default 110
- `x`, `y`: position as fractions of the frame
- `rotate`: angle in degrees
- `animate`: pop-in scale and fade, `true` by default

**Colours:** a palette name (`white black pink red orange yellow green mint
blue cyan purple magenta`), a `"#rrggbb"` value, or `[r, g, b]`.

Sizes are for a 1080-pixel-wide video and scale with the real width. Long
subtitles wrap to balanced lines automatically.

## Layout tips for Reels

- Keep text out of the bottom ~20% and the right edge. Instagram's caption,
  buttons and username cover those areas. `subtitle_y` 0.62–0.70 is safe.
- Pop words work best in the upper-middle (`y` 0.25–0.45), tilted -8° to 8°,
  on screen for 0.8–1.5 s, one or two per sentence at most.
- On a white box, use dark highlight colours (blue, green, pink, purple).
  On plain text, bright ones work (yellow, orange, mint, cyan).
- Audio is copied unchanged. The video is re-encoded as H.264 (CRF 18, yuv420p),
  which Instagram accepts.

## Files

- `fonts/<family>/`: font files and their OFL licence
- `scripts/fonts.py`: font registry, `load_font(key, size, weight)`, colour palette
- `scripts/font_sheet.py`: renders the catalogue image
- `scripts/burn_text.py`: renders the text as PNGs with Pillow, then ffmpeg overlays them with timed pop-in
- `examples/captions.json`: working example

Requires `ffmpeg`, `ffprobe` and Python with Pillow.
