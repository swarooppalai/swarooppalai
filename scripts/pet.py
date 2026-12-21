#!/usr/bin/env python3
"""Tiny Lab: a pixel golden labrador that lives on your GitHub profile and eats your commits.

Usage:
  python scripts/pet.py --out assets/pet.svg            # real data (needs GITHUB_TOKEN + GH_LOGIN)
  python scripts/pet.py --demo happy --out preview.svg  # fake data, for previewing a mood

Environment variables:
  GITHUB_TOKEN    token used for the GitHub GraphQL API (Actions provides one)
  GH_LOGIN        whose contributions feed the pet (Actions: github.repository_owner)
  PET_NAME        title shown on the card            (default: "tiny lab")
  PET_OWNER_NAME  name in the speech bubble          (default: first word of your GitHub name)
  PET_BIRTHDAY    YYYY-MM-DD the pet was born        (default: your account creation date)
"""
import argparse
import datetime as dt
import json
import os
import sys
import urllib.request
from xml.sax.saxutils import escape

# --------------------------------------------------------------------------- pixel font (5x7)

FONT = {
    "a": [".....", ".....", ".###.", "....#", ".####", "#...#", ".####"],
    "b": ["#....", "#....", "####.", "#...#", "#...#", "#...#", "####."],
    "c": [".....", ".....", ".####", "#....", "#....", "#....", ".####"],
    "d": ["....#", "....#", ".####", "#...#", "#...#", "#...#", ".####"],
    "e": [".....", ".....", ".###.", "#...#", "#####", "#....", ".###."],
    "f": ["..##.", ".#...", "####.", ".#...", ".#...", ".#...", ".#..."],
    "g": [".....", ".####", "#...#", "#...#", ".####", "....#", ".###."],
    "h": ["#....", "#....", "####.", "#...#", "#...#", "#...#", "#...#"],
    "i": ["..#..", ".....", ".##..", "..#..", "..#..", "..#..", ".###."],
    "j": ["...#.", ".....", "..##.", "...#.", "...#.", "#..#.", ".##.."],
    "k": ["#....", "#....", "#..#.", "#.#..", "##...", "#.#..", "#..#."],
    "l": [".##..", "..#..", "..#..", "..#..", "..#..", "..#..", ".###."],
    "m": [".....", ".....", "##.#.", "#.#.#", "#.#.#", "#.#.#", "#.#.#"],
    "n": [".....", ".....", "####.", "#...#", "#...#", "#...#", "#...#"],
    "o": [".....", ".....", ".###.", "#...#", "#...#", "#...#", ".###."],
    "p": [".....", "####.", "#...#", "#...#", "####.", "#....", "#...."],
    "q": [".....", ".####", "#...#", "#...#", ".####", "....#", "....#"],
    "r": [".....", ".....", "#.##.", "##..#", "#....", "#....", "#...."],
    "s": [".....", ".....", ".####", "#....", ".###.", "....#", "####."],
    "t": [".#...", ".#...", "####.", ".#...", ".#...", ".#..#", "..##."],
    "u": [".....", ".....", "#...#", "#...#", "#...#", "#..##", ".##.#"],
    "v": [".....", ".....", "#...#", "#...#", "#...#", ".#.#.", "..#.."],
    "w": [".....", ".....", "#...#", "#...#", "#.#.#", "#.#.#", ".#.#."],
    "x": [".....", ".....", "#...#", ".#.#.", "..#..", ".#.#.", "#...#"],
    "y": [".....", "#...#", "#...#", "#...#", ".####", "....#", ".###."],
    "z": [".....", ".....", "#####", "...#.", "..#..", ".#...", "#####"],
    "0": [".###.", "#...#", "#..##", "#.#.#", "##..#", "#...#", ".###."],
    "1": ["..#..", ".##..", "..#..", "..#..", "..#..", "..#..", ".###."],
    "2": [".###.", "#...#", "....#", "...#.", "..#..", ".#...", "#####"],
    "3": ["####.", "....#", "....#", ".###.", "....#", "....#", "####."],
    "4": ["...#.", "..##.", ".#.#.", "#..#.", "#####", "...#.", "...#."],
    "5": ["#####", "#....", "####.", "....#", "....#", "#...#", ".###."],
    "6": [".###.", "#....", "#....", "####.", "#...#", "#...#", ".###."],
    "7": ["#####", "....#", "...#.", "..#..", ".#...", ".#...", ".#..."],
    "8": [".###.", "#...#", "#...#", ".###.", "#...#", "#...#", ".###."],
    "9": [".###.", "#...#", "#...#", ".####", "....#", "....#", ".###."],
    "'": ["..#..", "..#..", ".....", ".....", ".....", ".....", "....."],
    ",": [".....", ".....", ".....", ".....", "..#..", "..#..", ".#..."],
    ".": [".....", ".....", ".....", ".....", ".....", ".....", "..#.."],
    "!": ["..#..", "..#..", "..#..", "..#..", "..#..", ".....", "..#.."],
    "?": [".###.", "#...#", "...#.", "..#..", "..#..", ".....", "..#.."],
    "-": [".....", ".....", ".....", ".###.", ".....", ".....", "....."],
    "_": [".....", ".....", ".....", ".....", ".....", ".....", "#####"],
}
SPACE_WIDTH = 3
DESCENDERS = set("gjpqy")  # drawn one row lower so their tails hang below the line


def glyph(ch):
    """Return (pixels, width) for a character, trimmed to its inked columns."""
    if ch == " ":
        return [], SPACE_WIDTH
    rows = FONT.get(ch)
    if rows is None:
        return None
    cols = [c for c in range(5) if any(r[c] == "#" for r in rows)]
    lo, hi = min(cols), max(cols)
    drop = 1 if ch in DESCENDERS else 0
    pixels = [(c - lo, y + drop) for y, r in enumerate(rows) for c in range(5) if r[c] == "#"]
    return pixels, hi - lo + 1


def clean_text(text):
    return "".join(ch for ch in text.lower() if ch == " " or ch in FONT).strip()


def layout_text(segments):
    """segments: [(text, color)] -> ({color: [(x, y)]}, width in font units)."""
    out, x = {}, 0
    for text, color in segments:
        for ch in text:
            g = glyph(ch)
            if g is None:
                continue
            pixels, w = g
            out.setdefault(color, []).extend((x + px, py) for px, py in pixels)
            x += w + 1
    return out, max(x - 1, 0)


# --------------------------------------------------------------------------- svg helpers

def fmt(n):
    return f"{n:.2f}".rstrip("0").rstrip(".")


def pixel_path(pixels, ox, oy, s, color, extra=""):
    """Merge pixels into horizontal runs and emit one <path>."""
    if not pixels:
        return ""
    rows = {}
    for x, y in set(pixels):
        rows.setdefault(y, []).append(x)
    d = []
    for y in sorted(rows):
        xs = sorted(rows[y])
        start = prev = xs[0]
        for x in xs[1:] + [None]:
            if x is not None and x == prev + 1:
                prev = x
                continue
            n = prev - start + 1
            d.append(f"M{fmt(ox + start * s)} {fmt(oy + y * s)}h{fmt(n * s)}v{fmt(s)}h{fmt(-n * s)}z")
            if x is not None:
                start = prev = x
    return f'<path fill="{color}" d="{"".join(d)}"{extra}/>'


def sprite(rows, palette, ox, oy, s):
    by_color = {}
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch in palette:
                by_color.setdefault(palette[ch], []).append((x, y))
    return "".join(pixel_path(px, ox, oy, s, color) for color, px in by_color.items())


# --------------------------------------------------------------------------- the pet

LAB_AWAKE = [
    ".......HHHHHHH..........",
    ".....SSHHHHHHHGG........",
    "....SSSGGGGGGGGGSS......",
    "...SSGGGGGGGGGGGGSS.....",
    "...SSGGEWGGGGGEWGSS.....",
    "...SDGGEEGGGGGEECDS.....",
    "...SDGGGCCCCCCCCGD......",
    "....DGGCCCCEENCCC.......",
    "....DGGCCCCEEECCC.......",
    ".....GGGCCCKKCCC........",
    "......GGCCCCCCC.........",
    "......RRRRRRRRR.........",
    ".....GGGGCTTGGGG........",
    "....GGGGGCCTCGGG........",
    "...GGGGGGCCCCCCGGG......",
    "...GGGGGGCCCCCCGGG......",
    "...SSSGGGGCCCCGGGG......",
    "...SSSGGGGGGGGGGGG......",
    "...DDDGGGGGG.GGGGG......",
    "....CCGGGG...GGGG.......",
    "......CCCC...CCCC.......",
]
LAB_ASLEEP = [
    ".......HHHHHHH..........",
    ".....SSHHHHHHHGG........",
    "....SSSGGGGGGGGGSS......",
    "...SSGGGGGGGGGGGGSS.....",
    "...SSGGGGGGGGGGGGSS.....",
    "...SDGGKKGGGGGGKKDS.....",
    "...SDGGGCCCCCCCCGD......",
    "....DGGCCCCEENCCC.......",
    "....DGGCCCCEEECCC.......",
    ".....GGGCCCKKCCC........",
    "......GGCCCCCCC.........",
    "......RRRRRRRRR.........",
    ".....GGGGCTTGGGG........",
    "....GGGGGCCTCGGG........",
    "...GGGGGGCCCCCCGGG......",
    "...GGGGGGCCCCCCGGG......",
    "...SSSGGGGCCCCGGGG......",
    "...SSSGGGGGGGGGGGG......",
    "...DDDGGGGGG.GGGGG......",
    "....CCGGGG...GGGG.......",
    "......CCCC...CCCC.......",
]
LAB_PALETTE = {
    "H": "#fce192",  # bright golden highlight
    "G": "#f2be54",  # golden coat
    "S": "#d49735",  # mid-shade (ears, haunch)
    "D": "#a86e20",  # deep golden shadow
    "C": "#fff0cc",  # cream muzzle, chest, paws
    "W": "#ffffff",  # eye shine
    "E": "#1e1614",  # eyes & nose
    "N": "#4e3c38",  # nose highlight
    "K": "#5a381e",  # mouth / closed eyelids
    "R": "#d93b3b",  # red collar
    "T": "#ffd54f",  # gold collar tag
}
TAIL_UP = [(1, 14), (2, 14), (1, 15), (2, 15), (2, 16)]
TAIL_DOWN = [(0, 15), (1, 15), (0, 16), (1, 16), (2, 16), (1, 17), (2, 17)]
TONGUE = [(11, 10), (12, 10), (11, 11)]
BOWL_FULL = [
    "..KFK...",
    ".KFKKF..",
    "BBBBBBBB",
    ".DDDDDD.",
]
BOWL_EMPTY = [
    "........",
    ".DDDDDD.",
    "BBBBBBBB",
    ".DDDDDD.",
]
BOWL_PALETTE = {
    "K": "#8c5228",  # kibble
    "F": "#b8733e",  # kibble highlight
    "B": "#e05252",  # bowl body
    "D": "#9e2f2f",  # bowl rim/shade
}
HEART = [".##.##.", "#######", "#######", ".#####.", "..###..", "...#..."]
CLOUD = ["....####....", "..########..", "############"]

MOODS = {
    # mood: (wag seconds, hearts, caption line 1, caption line 2)
    "ecstatic": (0.35, 3, "tail going 100 mph", "you've been feeding it well"),
    "happy": (0.55, 1, "it hoards my commits", "no commits, it naps"),
    "content": (0.9, 0, "belly full, feeling cozy", "no commits, it naps"),
    "peckish": (1.5, 0, "it's eyeing my keyboard", "no commits, it naps"),
    "hungry": (2.2, 0, "it's getting a little hungry", "one commit would do"),
    "napping": (0, 0, "shh, it's napping", "a commit will wake it up"),
}

MONO = "ui-monospace,SFMono-Regular,'SF Mono',Menlo,Consolas,'Liberation Mono',monospace"
SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI','Noto Sans',Helvetica,Arial,sans-serif"


def pick_mood(days_since, week):
    if days_since <= 1 and week >= 30:
        return "ecstatic"
    if days_since == 0:
        return "happy"
    if days_since == 1:
        return "content"
    if days_since <= 3:
        return "peckish"
    if days_since <= 6:
        return "hungry"
    return "napping"


def plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def render(stats):
    W, H = 840, 320
    mood = stats["mood"]
    bob, hearts, cap1, cap2 = MOODS[mood]
    p = []
    p.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        f'role="img" aria-labelledby="t">'
    )
    p.append(
        f'<title id="t">{escape(stats["pet_name"])} is {mood}. {stats["week"]} contributions this week, '
        f'{stats["streak"]} day streak.</title>'
    )
    p.append(
        '<defs>'
        '<pattern id="dots" width="14" height="14" patternUnits="userSpaceOnUse">'
        '<rect x="6" y="6" width="2" height="2" fill="#3556b8"/></pattern>'
        '<clipPath id="scene"><rect x="32" y="60" width="476" height="232"/></clipPath>'
        '</defs>'
    )
    # card
    p.append(f'<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="20" fill="#0b1a33" stroke="#1f3b66" stroke-width="1.5"/>')
    p.append(
        f'<text x="36" y="40" fill="#6ea8fe" font-family="{MONO}" font-size="12" font-weight="700" '
        f'letter-spacing="2">{escape(stats["pet_name"].upper())}</text>'
    )

    # scene frame
    SX, SY, SW, SH = 32, 60, 476, 232
    GY = SY + SH - 34
    p.append(f'<rect x="{SX - 4}" y="{SY - 4}" width="{SW + 8}" height="{SH + 8}" fill="#10245e"/>')
    p.append(f'<g clip-path="url(#scene)" shape-rendering="crispEdges">')
    p.append(f'<rect x="{SX}" y="{SY}" width="{SW}" height="{SH}" fill="#22409a"/>')
    p.append(f'<rect x="{SX}" y="{SY}" width="{SW}" height="{SH}" fill="url(#dots)"/>')
    # drifting clouds
    for cx, cy, dur, drift in ((SX + 40, SY + 16, 26, 60), (SX + 350, SY + 8, 34, -50)):
        p.append(
            f'<g>{sprite(CLOUD, {"#": "#3d62d1"}, cx, cy, 6)}'
            f'<animateTransform attributeName="transform" type="translate" values="0 0;{drift} 0;0 0" '
            f'dur="{dur}s" repeatCount="indefinite"/></g>'
        )
    # ground
    p.append(f'<rect x="{SX}" y="{GY}" width="{SW}" height="{SH - (GY - SY)}" fill="#1a3480"/>')
    p.append(f'<rect x="{SX}" y="{GY}" width="{SW}" height="4" fill="#3a5fd0"/>')
    for gx in range(SX + 10, SX + SW, 46):
        p.append(f'<rect x="{gx}" y="{GY + 14}" width="8" height="4" fill="#24439a"/>')

    # the pet (golden labrador)
    S = 7
    CX, CY = SX + 34, GY - 21 * S + 4
    p.append(f'<rect x="{CX + 3 * S}" y="{GY + 5}" width="{16 * S}" height="6" fill="#122a6b"/>')
    asleep = mood == "napping"
    body = sprite(LAB_ASLEEP if asleep else LAB_AWAKE, LAB_PALETTE, CX, CY, S)

    if asleep:
        tail = pixel_path(TAIL_DOWN, CX, CY, S, LAB_PALETTE["S"])
        anim = (
            '<animateTransform attributeName="transform" type="translate" values="0 0;0 2" '
            'keyTimes="0;0.5" dur="3s" calcMode="discrete" repeatCount="indefinite"/>'
        )
        p.append(f'<g>{tail}{body}{anim}</g>')
    else:
        t_up = pixel_path(TAIL_UP, CX, CY, S, LAB_PALETTE["G"])
        t_dn = pixel_path(TAIL_DOWN, CX, CY, S, LAB_PALETTE["S"])
        wag_up = (
            f'<g>{t_up}<animate attributeName="opacity" values="1;0" '
            f'keyTimes="0;0.5" dur="{bob}s" calcMode="discrete" repeatCount="indefinite"/></g>'
        )
        wag_dn = (
            f'<g opacity="0">{t_dn}<animate attributeName="opacity" values="0;1" '
            f'keyTimes="0;0.5" dur="{bob}s" calcMode="discrete" repeatCount="indefinite"/></g>'
        )
        # blink: cover eyes with golden coat briefly
        lid = pixel_path([(7, 4), (8, 4), (7, 5), (8, 5), (13, 4), (14, 4), (13, 5), (14, 5)], CX, CY, S, LAB_PALETTE["G"])
        blink = (
            f'<g opacity="0">{lid}<animate attributeName="opacity" values="0;1;0" '
            f'keyTimes="0;0.93;0.97" dur="4.2s" calcMode="discrete" repeatCount="indefinite"/></g>'
        )
        pant = ""
        if mood in ("ecstatic", "happy"):
            tongue = pixel_path(TONGUE, CX, CY, S, "#ff7a9a")
            pant = (
                f'<g opacity="0">{tongue}<animate attributeName="opacity" values="0;1" '
                f'keyTimes="0;0.5" dur="0.7s" calcMode="discrete" repeatCount="indefinite"/></g>'
            )
        bob_dur = fmt(bob * 1.4)
        anim = (
            f'<animateTransform attributeName="transform" type="translate" values="0 0;0 -4" '
            f'keyTimes="0;0.5" dur="{bob_dur}s" calcMode="discrete" repeatCount="indefinite"/>'
        )
        p.append(f'<g>{wag_up}{wag_dn}{body}{blink}{pant}{anim}</g>')

    # food bowl
    bowl = BOWL_FULL if mood in ("ecstatic", "happy", "content") else BOWL_EMPTY
    p.append(sprite(bowl, BOWL_PALETTE, CX + 22 * S + 8, GY - 4 * 5 + 4, 5))

    # floating hearts / zzz
    for i in range(hearts):
        hx = CX + 17 * S + (i % 2) * 20 - 10 * (i // 2)
        dur = 2.4
        begin = fmt(i * dur / max(hearts, 1))
        p.append(
            f'<g opacity="0">{sprite(HEART, {"#": "#ff7a9a"}, hx, CY - 4, 3)}'
            f'<animate attributeName="opacity" values="0;1;1;0" keyTimes="0;0.15;0.7;1" dur="{dur}s" begin="{begin}s" repeatCount="indefinite"/>'
            f'<animateTransform attributeName="transform" type="translate" values="0 0;0 -16;0 -32;0 -48" '
            f'calcMode="discrete" dur="{dur}s" begin="{begin}s" repeatCount="indefinite"/></g>'
        )
    if asleep:
        for i in range(3):
            zp, _ = layout_text([("z", "#c9d8ff")])
            zx, zy, s = CX + 17 * S + 4 + i * 16, CY - 2 - i * 14, 2 + i * 0.5
            begin = fmt(i * 0.9)
            p.append(
                f'<g opacity="0">{pixel_path(zp["#c9d8ff"], zx, zy, s, "#c9d8ff")}'
                f'<animate attributeName="opacity" values="0;1;0" keyTimes="0;0.3;1" dur="2.7s" begin="{begin}s" repeatCount="indefinite"/>'
                f'<animateTransform attributeName="transform" type="translate" values="0 0;6 -10" '
                f'dur="2.7s" begin="{begin}s" repeatCount="indefinite"/></g>'
            )

    # speech bubble
    BX, BY, BW, BH, B = 280, 96, 216, 80, 4
    ink, white, blue = "#0f1f4a", "#f8fafc", "#2563eb"
    p.append(f'<rect x="{BX + B}" y="{BY}" width="{BW - 2 * B}" height="{BH}" fill="{ink}"/>')
    p.append(f'<rect x="{BX}" y="{BY + B}" width="{BW}" height="{BH - 2 * B}" fill="{ink}"/>')
    p.append(f'<rect x="{BX + B}" y="{BY + B}" width="{BW - 2 * B}" height="{BH - 2 * B}" fill="{white}"/>')
    p.append(f'<rect x="{BX + 2 * B}" y="{BY + BH - 2 * B}" width="{BW - 4 * B}" height="{B}" fill="#cbd5e1"/>')
    # tail, stepping down-left toward the pet
    tail_ink = [(0, 3), (1, 2), (1, 3), (2, 1), (2, 3), (3, 0), (3, 2), (3, 3)]
    tail_white = [(2, 2), (3, 1)]
    tx, ty = BX - 4 * B + B, BY + BH - 6 * B
    p.append(pixel_path(tail_ink, tx, ty, B, ink))
    p.append(pixel_path(tail_white, tx, ty, B, white))
    p.append(f'<rect x="{BX + B}" y="{ty + B}" width="{B}" height="{2 * B}" fill="{white}"/>')

    name = stats["owner_name"]
    inner_w = BW - 2 * B - 24
    one_line, w1 = layout_text([("hi, i'm ", "#0f172a"), (name, blue)])
    if w1 and inner_w / w1 >= 2:
        s = min(4, inner_w / w1)
        lines = [(one_line, w1)]
    else:
        l1, a = layout_text([("hi, i'm", "#0f172a")])
        l2, b = layout_text([(name, blue)])
        s = max(1, min(3.5, inner_w / max(a, b, 1)))
        lines = [(l1, a), (l2, b)]
    line_h = 8 * s
    gap = 3 * s
    total_h = len(lines) * line_h + (len(lines) - 1) * gap
    ty0 = BY + (BH - B - total_h) / 2
    for i, (pix, w) in enumerate(lines):
        lx = BX + B + 12
        ly = ty0 + i * (line_h + gap)
        for color, px in pix.items():
            p.append(pixel_path(px, lx, ly, s, color))
    p.append('</g>')

    # stats panel
    LX, VX = 540, 668
    rows = [
        ("MOOD", mood),
        ("FED THIS WEEK", plural(stats["week"], "contribution")),
        ("STREAK", plural(stats["streak"], "day")),
        ("AGE", stats["age"]),
        ("LOVE", None),
    ]
    for i, (label, value) in enumerate(rows):
        y = 112 + i * 30
        p.append(
            f'<text x="{LX}" y="{y}" fill="#6ea8fe" font-family="{MONO}" font-size="11" font-weight="700" '
            f'letter-spacing="1.5">{label}</text>'
        )
        if value is not None:
            p.append(f'<text x="{VX}" y="{y}" fill="#e6edf3" font-family="{MONO}" font-size="14">{escape(value)}</text>')
    ly = 112 + 4 * 30 - 11
    for i in range(10):
        x = VX + i * 15
        if i < stats["love"]:
            p.append(f'<rect x="{x}" y="{ly}" width="12" height="12" fill="#6ea8fe"/>')
        else:
            p.append(f'<rect x="{x + 0.75}" y="{ly + 0.75}" width="10.5" height="10.5" fill="none" stroke="#3b5998" stroke-width="1.5"/>')

    p.append(f'<text x="{LX}" y="268" fill="#8ba3c7" font-family="{SANS}" font-size="14">{escape(cap1)}</text>')
    p.append(f'<text x="{LX}" y="290" fill="#8ba3c7" font-family="{SANS}" font-size="14">{escape(cap2)}</text>')
    p.append('</svg>')
    return "\n".join(x for x in p if x)


# --------------------------------------------------------------------------- data

QUERY = """
query($login: String!) {
  user(login: $login) {
    login
    name
    createdAt
    contributionsCollection {
      contributionCalendar {
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}
"""


def fetch(login, token):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": login}}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json", "User-Agent": "tiny-clawd"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        body = json.load(r)
    if body.get("errors") or not body.get("data", {}).get("user"):
        sys.exit(f"GitHub API error: {body.get('errors') or 'user not found'}")
    return body["data"]["user"]


def format_age(bday, today):
    days = max(0, (today - bday).days)
    if days < 365:
        return plural(days, "day")
    years = today.year - bday.year - ((today.month, today.day) < (bday.month, bday.day))
    try:
        anniversary = bday.replace(year=bday.year + years)
    except ValueError:  # born on 29 Feb
        anniversary = dt.date(bday.year + years, 3, 1)
    return f"{plural(years, 'yr')} {plural((today - anniversary).days, 'day')}"


def compute_stats(user):
    days = sorted(
        (d["date"], d["contributionCount"])
        for w in user["contributionsCollection"]["contributionCalendar"]["weeks"]
        for d in w["contributionDays"]
    )
    counts = [c for _, c in days]
    today = dt.date.fromisoformat(days[-1][0])

    days_since = next((i for i, c in enumerate(reversed(counts)) if c > 0), 999)
    streak = 0
    tail = counts if counts[-1] > 0 else counts[:-1]  # today not over yet: don't break the streak
    for c in reversed(tail):
        if c == 0:
            break
        streak += 1
    week = sum(counts[-7:])
    love = sum(1 for c in counts[-10:] if c > 0)

    bday_env = os.environ.get("PET_BIRTHDAY", "").strip()
    bday = dt.date.fromisoformat(bday_env) if bday_env else dt.date.fromisoformat(user["createdAt"][:10])
    owner = os.environ.get("PET_OWNER_NAME", "").strip() or (user.get("name") or "").split(" ")[0] or user["login"]

    return {
        "mood": pick_mood(days_since, week),
        "week": week,
        "streak": streak,
        "love": love,
        "age": format_age(bday, today),
        "owner_name": clean_text(owner) or clean_text(user["login"]) or "me",
        "pet_name": os.environ.get("PET_NAME", "").strip() or "tiny lab",
    }


DEMO = {
    "ecstatic": dict(week=52, streak=23, love=10),
    "happy": dict(week=18, streak=6, love=8),
    "content": dict(week=11, streak=4, love=6),
    "peckish": dict(week=5, streak=0, love=4),
    "hungry": dict(week=1, streak=0, love=1),
    "napping": dict(week=0, streak=0, love=0),
}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="assets/pet.svg")
    ap.add_argument("--demo", choices=sorted(DEMO), help="render fake data for a mood instead of calling GitHub")
    args = ap.parse_args()

    if args.demo:
        stats = dict(
            DEMO[args.demo],
            mood=args.demo,
            age="12 days",
            owner_name=clean_text(os.environ.get("PET_OWNER_NAME", "") or "friend"),
            pet_name=os.environ.get("PET_NAME", "") or "tiny lab",
        )
    else:
        login = os.environ.get("GH_LOGIN") or os.environ.get("GITHUB_REPOSITORY_OWNER")
        token = os.environ.get("GITHUB_TOKEN")
        if not login or not token:
            sys.exit("Set GH_LOGIN and GITHUB_TOKEN (or use --demo).")
        stats = compute_stats(fetch(login, token))

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="\n") as f:
        f.write(render(stats))
    print(f"wrote {args.out}: {stats['mood']}, {stats['week']} this week, {stats['streak']} day streak")


if __name__ == "__main__":
    main()
