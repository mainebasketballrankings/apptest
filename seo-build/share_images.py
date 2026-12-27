#!/usr/bin/env python3
"""One picture per basketball team (1200x630) for link previews: the school's
logo and colors over the hardwood banner. Written to teams/share/<slug>.jpg.
Runs in the Site workflow, before ghost_pages.py points each page at its picture."""
import io
import json
import os
import sys

import requests
from PIL import Image, ImageChops, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1200, 630
TOP, BOTTOM = 150, 480          # the band in the school's color
CARD = (56, 105, 476, 525)      # white card holding the logo


def rgb(c, default):
    try:
        c = c.lstrip("#")
        return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return default


def light(c):
    return (0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]) > 165


def font(size):
    return ImageFont.truetype(os.path.join(HERE, "share_font.ttf"), size)


def fit(draw, text, width, size, smallest):
    while size > smallest and draw.textlength(text, font=font(size)) > width:
        size -= 2
    return font(size)


def trim(logo):
    """Cut the empty margin (clear or white) off a logo and set it on white."""
    logo = logo.convert("RGBA")
    flat = Image.new("RGBA", logo.size, "white")
    flat.alpha_composite(logo)
    flat = flat.convert("RGB")
    box = ImageChops.difference(flat, Image.new("RGB", flat.size, "white")).convert("L").point(lambda v: 255 if v > 12 else 0).getbbox()
    return flat.crop(box) if box else flat


def picture(bg, team, logo):
    im = bg.copy()
    d = ImageDraw.Draw(im)
    main, alt = rgb(team.get("color"), (20, 30, 60)), rgb(team.get("alt"), (255, 255, 255))
    ink = (17, 17, 17) if light(main) else (255, 255, 255)
    d.rectangle((0, TOP, W, BOTTOM), fill=main)
    d.rectangle((0, TOP - 10, W, TOP - 1), fill=alt)
    d.rectangle((0, BOTTOM + 1, W, BOTTOM + 10), fill=alt)
    left = 70
    if logo:
        d.rounded_rectangle(CARD, 26, fill="white", outline=main, width=8)
        room = CARD[2] - CARD[0] - 64
        s = min(room / logo.width, room / logo.height)
        logo = logo.resize((max(1, round(logo.width * s)), max(1, round(logo.height * s))), Image.LANCZOS)
        im.paste(logo, ((CARD[0] + CARD[2] - logo.width) // 2, (CARD[1] + CARD[3] - logo.height) // 2))
        left = CARD[2] + 44
    room = W - left - 50
    name = team["school"].upper()
    # Long names go on two lines, split where the halves are closest in length.
    lines = [name]
    words = name.replace("-", "- ").split(" ") if d.textlength(name, font=font(96)) > room else []
    if len(words) > 1:
        join = lambda w: " ".join(w).replace("- ", "-")
        k = min(range(1, len(words)), key=lambda i: abs(len(join(words[:i])) - len(join(words[i:]))))
        lines = [join(words[:k]), join(words[k:])]
    size = 150 if len(lines) == 1 else 94
    f = min((fit(d, x, room, size, 40) for x in lines), key=lambda x: x.size)
    sub = f"{team['gender'].upper()} BASKETBALL"
    g = fit(d, sub, room, 62 if len(lines) == 1 else 54, 30)
    gap, small = round(f.size * 1.12), round(g.size * 0.75)
    y = (TOP + BOTTOM) / 2 - (gap * len(lines) + small + (10 if len(lines) == 1 else 26)) / 2 + gap / 2
    for x in lines:
        d.text((left, y), x, font=f, fill=ink, anchor="lm")
        y += gap
    d.text((left, y - gap / 2 + small / 2 + 18), sub, font=g, fill=ink, anchor="lm")
    b = font(46)
    x = left if logo else W // 2
    for off, fill in ((3, (0, 0, 0)), (0, (255, 255, 255))):
        d.text((x + off, 552 + off), "MAINE BASKETBALL RANKINGS", font=b, fill=fill, anchor="lm" if logo else "mm")
    return im


def main():
    teams = [t for t in json.load(open(os.environ["GHOST_DATA_FILE"])) if t["plays"]]
    out = os.path.join(os.environ.get("SITE_DIR", "."), "teams", "share")
    os.makedirs(out, exist_ok=True)
    bg = Image.open(os.path.join(HERE, "share_bg.jpg")).convert("RGB")
    logos, bare = {}, []
    for t in teams:
        url = t.get("logo")
        if url and url not in logos:
            try:
                r = requests.get(url, timeout=20)
                r.raise_for_status()
                logos[url] = trim(Image.open(io.BytesIO(r.content)))
            except Exception as e:
                print(f"{t['school']}: logo didn't load ({e})")
                logos[url] = None
        if url and not logos[url]:
            bare.append(t["slug"])          # try again next run rather than share one with no logo
            continue
        picture(bg, t, logos.get(url)).save(os.path.join(out, f"{t['slug']}.jpg"), quality=80, optimize=True)
    print(f"Share pictures: {len(teams) - len(bare)} made, {len(bare)} skipped")


if __name__ == "__main__":
    main()
