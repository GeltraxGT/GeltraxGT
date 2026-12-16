#!/usr/bin/env python3
"""Generate GeltraxGT's profile panels: assets/hero.svg + assets/panel-v2.svg.

Pixel-art animated SVGs in the style of a two-panel profile header:
  hero.svg  - pixel whale + koi scene with bio lines (static art)
  panel-v2.svg - "Now building" chips + GitHub last-12-months pixel stats

Data comes from the GitHub GraphQL API. In CI the token is GITHUB_TOKEN;
locally a saved GraphQL response can be rendered with --data snapshot.json.
When a panel changes, the ?v= cache-buster in README.md is bumped.
It never rewrites any other README content: the short portfolio README
stays short, and the full project list lives in PROJECTS.md.
"""
import argparse
import datetime
import json
import math
import os
import random
import re
import sys
import urllib.request

LOGIN = "GeltraxGT"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Repos excluded from the language byte-share computation only (they still
# count toward public repos and contributions). Skill-Info is a library of
# tens of thousands of collected component/icon files; its bytes would swamp
# the languages of the code actually written here.
LANGUAGE_EXCLUDE_REPOS = {"Skill-Info"}

# ---------------------------------------------------------------- palette
CARD_BG = "#0b0f14"
CARD_BORDER = "#1e2833"
INK = "#f0f3f6"
GREY = "#8b949e"
ACCENT = "#58a6ff"
TEAL = "#2dd4bf"
ORANGE = "#f4a259"
CHIP_BG = "#141a21"
CHIP_BORDER = "#2a333f"
FONT = "-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"

GRAPH_RAMP = ["#121a26", "#1c3d63", "#2166c2", "#3b9eff", "#a5d6ff"]


def graph_level(count):
    if count <= 0:
        return 0
    if count <= 3:
        return 1
    if count <= 9:
        return 2
    if count <= 24:
        return 3
    return 4


# ---------------------------------------------------------------- sprites
def in_ellipse(x, y, cx, cy, rx, ry):
    return ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1.0


def in_tri(x, y, ax, ay, bx, by, cx, cy):
    def sign(px, py, qx, qy, rx, ry):
        return (px - rx) * (qy - ry) - (qx - rx) * (py - ry)
    d1 = sign(x, y, ax, ay, bx, by)
    d2 = sign(x, y, bx, by, cx, cy)
    d3 = sign(x, y, cx, cy, ax, ay)
    neg = (d1 < 0) or (d2 < 0) or (d3 < 0)
    pos = (d1 > 0) or (d2 > 0) or (d3 > 0)
    return not (neg and pos)


def in_poly(x, y, pts):
    inside = False
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            if x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                inside = not inside
    return inside


def outline(grid, w, h, colour):
    """Darken edge pixels (adjacent to transparency)."""
    out = dict(grid)
    for (x, y) in grid:
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            if (x + dx, y + dy) not in grid:
                out[(x, y)] = colour
                break
    return out


def whale_sprite():
    """64x30 pixel whale, facing right. Returns {(x, y): colour}."""
    W, H = 64, 30
    BODY, DARK, BELLY, GROOVE = "#7d8a63", "#57634a", "#e2e8ee", "#bcc6d0"
    TEAL_P, FIN = "#2a9d8f", "#4c5540"
    grid = {}
    for y in range(H):
        for x in range(W):
            body = (in_ellipse(x, y, 36, 14, 24, 12)
                    or in_ellipse(x, y, 50, 15, 12.5, 10.5)
                    or in_ellipse(x, y, 54, 11.5, 9, 8)
                    or in_poly(x, y, [(16, 10), (16, 19), (8, 16.5), (8, 12.5)]))
            fluke = (in_tri(x, y, 9, 13, 0, 3, 4, 13.8)
                     or in_tri(x, y, 9, 16, 0, 26, 4, 15.2))
            fin = in_poly(x, y, [(38, 20), (28, 29.5), (24, 29.5), (32, 19)])
            if fluke or fin:
                grid[(x, y)] = FIN
            elif body:
                belly_line = 17.5 + 2.0 * math.sin((x - 14) / 48 * math.pi)
                if y >= belly_line and x >= 15:
                    grid[(x, y)] = GROOVE if (42 <= x <= 60 and x % 3 == 0) else BELLY
                elif y >= belly_line - 2.5 and x >= 15:
                    grid[(x, y)] = "#6b7757"
                elif in_ellipse(x, y, 53, 9, 5, 2.2) and (x + y) % 2 == 0:
                    grid[(x, y)] = TEAL_P
                elif y <= 5:
                    grid[(x, y)] = DARK
                elif y <= 7 and (x + y) % 2 == 0:
                    grid[(x, y)] = DARK
                else:
                    grid[(x, y)] = BODY
    # details
    for x, y in [(54, 13), (55, 13), (54, 14), (55, 14)]:
        grid[(x, y)] = "#10151c"        # eye
    grid[(55, 13)] = "#ffffff"          # sparkle
    grid[(51, 17)] = ORANGE             # cheek mark
    grid[(52, 17)] = ORANGE
    for x, y in [(62, 17), (61, 18), (59, 19), (56, 20), (53, 20)]:
        if (x, y) in grid:
            grid[(x, y)] = DARK         # mouth
    for x, y in [(28, 5), (34, 4), (40, 4), (45, 5)]:
        if (x, y) in grid:
            grid[(x, y)] = "#9aa87f"    # back highlight
    grid = outline(grid, W, H, "#2e3626")
    for x, y in [(54, 13), (54, 14), (55, 14)]:
        grid[(x, y)] = "#10151c"
    grid[(55, 13)] = "#ffffff"
    grid[(51, 17)] = ORANGE
    grid[(52, 17)] = ORANGE
    return grid, W, H


def koi_sprite(body_c, fin_c, patch_c):
    """26x10 pixel koi, facing right."""
    W, H = 26, 10
    grid = {}
    for y in range(H):
        for x in range(W):
            body = (in_ellipse(x, y, 15, 4.8, 10, 3.4)
                    or in_poly(x, y, [(8, 3), (8, 6.6), (3, 4.8)]))
            tail = (in_tri(x, y, 3.5, 4.8, 0, 0.5, 1.2, 4.8)
                    or in_tri(x, y, 3.5, 4.8, 0, 9, 1.2, 4.8))
            dorsal = in_tri(x, y, 11, 1.8, 17, 1.8, 14, 0)
            pec = in_tri(x, y, 18.5, 6.8, 15, 9.5, 17.5, 9.5)
            if tail or dorsal or pec:
                grid[(x, y)] = fin_c
            elif body:
                grid[(x, y)] = body_c
    for x, y in [(13, 3), (14, 3), (13, 4), (18, 5), (19, 5), (19, 6)]:
        if (x, y) in grid:
            grid[(x, y)] = patch_c
    grid = outline(grid, W, H, "#3a2c20" if body_c == "#f2c14e" else "#2c3a4a")
    grid[(22, 4)] = "#10151c"
    return grid, W, H


def sprite_rects(grid, scale=1.0):
    """Merge horizontal runs of one colour into rects (slight overlap
    so non-integer scales do not leave hairline seams)."""
    rows = {}
    for (x, y), c in grid.items():
        rows.setdefault(y, []).append((x, c))
    out = []
    for y in sorted(rows):
        cells = sorted(rows[y])
        start_x, colour = cells[0]
        prev_x = start_x
        for x, c in cells[1:]:
            if c == colour and x == prev_x + 1:
                prev_x = x
                continue
            out.append(rect(start_x * scale, y * scale,
                            (prev_x - start_x + 1) * scale + 0.25,
                            scale + 0.25, colour))
            start_x, colour, prev_x = x, c, x
        out.append(rect(start_x * scale, y * scale,
                        (prev_x - start_x + 1) * scale + 0.25,
                        scale + 0.25, colour))
    return "".join(out)


def rect(x, y, w, h, fill, extra=""):
    return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
            f'fill="{fill}"{extra}/>')


def text(x, y, s, size, fill=INK, weight="400", anchor="start", spacing=None):
    sp = f' letter-spacing="{spacing}"' if spacing else ""
    return (f'<text x="{x}" y="{y}" font-family="{FONT}" font-size="{size}" '
            f'font-weight="{weight}" fill="{fill}" text-anchor="{anchor}"{sp}>{s}</text>')


# ---------------------------------------------------------------- hero
def hero_svg():
    rng = random.Random(20261212)
    W, H, SCENE_H = 300, 450, 262
    parts = []
    parts.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
        f'viewBox="0 0 {W} {H}" role="img">')
    parts.append(
        '<defs>'
        '<linearGradient id="sea" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0" stop-color="#0e2a47"/>'
        '<stop offset="0.55" stop-color="#0a1e35"/>'
        '<stop offset="1" stop-color="#061426"/>'
        '</linearGradient>'
        f'<clipPath id="card"><rect width="{W}" height="{H}" rx="14"/></clipPath>'
        '</defs>')
    parts.append(f'<g clip-path="url(#card)">')
    parts.append(rect(0, 0, W, H, CARD_BG))
    parts.append(rect(0, 0, W, SCENE_H, "url(#sea)"))

    # light rays
    for x0, wdt, op in [(38, 34, 0.05), (118, 52, 0.07), (214, 30, 0.045)]:
        parts.append(
            f'<polygon points="{x0},0 {x0 + wdt},0 {x0 + wdt + 46},{SCENE_H} '
            f'{x0 + 30},{SCENE_H}" fill="#bfe3ff" opacity="{op}"/>')

    # dissolving surface pixels
    for _ in range(90):
        x = rng.randrange(0, W, 4)
        y = int(rng.random() ** 2.2 * 74)
        c = rng.choice(["#7fd4ff", "#2dd4bf", "#58a6ff", "#bfe3ff"])
        op = round(rng.uniform(0.25, 0.95), 2)
        s = rng.choice([3, 4, 4, 5])
        tw = ""
        if rng.random() < 0.35:
            dur = round(rng.uniform(2.2, 4.5), 1)
            begin = round(rng.uniform(-4, 0), 1)
            tw = (f'<animate attributeName="opacity" values="{op};0.15;{op}" '
                  f'dur="{dur}s" begin="{begin}s" repeatCount="indefinite"/>')
        parts.append(f'<rect x="{x}" y="{y}" width="{s}" height="{s}" '
                     f'fill="{c}" opacity="{op}">{tw}</rect>')

    # plankton
    for _ in range(46):
        x = rng.randrange(4, W - 4)
        y = rng.randrange(30, SCENE_H - 26)
        op = round(rng.uniform(0.15, 0.6), 2)
        dur = round(rng.uniform(2.6, 5.2), 1)
        begin = round(rng.uniform(-5, 0), 1)
        parts.append(
            f'<rect x="{x}" y="{y}" width="2" height="2" fill="#bfe3ff" opacity="{op}">'
            f'<animate attributeName="opacity" values="{op};0.05;{op}" '
            f'dur="{dur}s" begin="{begin}s" repeatCount="indefinite"/></rect>')

    # seabed + seaweed
    bed = []
    for x in range(0, W, 6):
        top = SCENE_H - 14 - int(6 * math.sin(x / 47) ** 2) - rng.choice([0, 0, 3])
        bed.append(rect(x, top, 6, SCENE_H - top, "#0a1a12"))
        if rng.random() < 0.3:
            bed.append(rect(x, top - 3, 3, 3, "#14532d"))
    parts.append("".join(bed))
    for sx in (26, 58, 238, 268):
        blades = []
        for b in range(3):
            bx = sx + b * 5
            bh = rng.randrange(26, 44)
            for i in range(bh // 4):
                sway = round(math.sin(i / 3.2) * 2)
                blades.append(rect(bx + sway, SCENE_H - 12 - i * 4, 3, 4,
                                   "#1d7a4f" if i % 2 else "#166534"))
        parts.append(
            f'<g>{"".join(blades)}'
            f'<animateTransform attributeName="transform" type="rotate" '
            f'values="-2.5 {sx + 5} {SCENE_H - 10};2.5 {sx + 5} {SCENE_H - 10};'
            f'-2.5 {sx + 5} {SCENE_H - 10}" dur="5.5s" '
            f'begin="{-sx / 60:.1f}s" repeatCount="indefinite"/></g>')
    for cx, cy, c in [(96, SCENE_H - 16, ORANGE), (104, SCENE_H - 13, "#e76f51"),
                      (196, SCENE_H - 15, TEAL), (204, SCENE_H - 12, "#2a9d8f")]:
        parts.append(rect(cx, cy, 4, 4, c))

    # koi (behind whale, upper lane, swimming right-to-left)
    koi2, kw, kh = koi_sprite("#b8d2ec", "#e0524d", "#e0524d")
    parts.append(
        f'<g opacity="0.95"><g>'
        f'<animateTransform attributeName="transform" type="translate" '
        f'values="340 58;-80 58" dur="23s" begin="-9s" repeatCount="indefinite"/>'
        f'<g><animateTransform attributeName="transform" type="translate" '
        f'values="0 0;0 5;0 0" dur="3.4s" repeatCount="indefinite"/>'
        f'<g transform="scale(-2.3 2.3)">{sprite_rects(koi2)}</g></g></g></g>')

    # whale
    whale, ww, wh = whale_sprite()
    scale = 3.6
    tail = {k: v for k, v in whale.items() if k[0] <= 13}
    body = {k: v for k, v in whale.items() if k[0] > 13}
    wx, wy = 34, 88
    parts.append(
        f'<g transform="translate({wx} {wy})"><g>'
        f'<animateTransform attributeName="transform" type="translate" '
        f'values="0 0;0 -6;0 0" dur="5.2s" repeatCount="indefinite"/>'
        f'<g><animateTransform attributeName="transform" type="rotate" '
        f'values="-1.1 108 51;1.1 108 51;-1.1 108 51" dur="5.2s" '
        f'repeatCount="indefinite"/>'
        f'<g transform="scale({scale})">'
        f'<g><animateTransform attributeName="transform" type="rotate" '
        f'values="-4 14 15;4 14 15;-4 14 15" dur="2.6s" repeatCount="indefinite"/>'
        f'{sprite_rects(tail)}</g>'
        f'{sprite_rects(body)}</g></g></g></g>')

    # bubbles from the whale
    for i in range(6):
        bx = 240 + (i % 3) * 8
        dur = 4.6 + i * 0.7
        begin = -i * 1.35
        size = 3 + (i % 3)
        parts.append(
            f'<rect x="{bx}" y="98" width="{size}" height="{size}" fill="none" '
            f'stroke="#bfe3ff" stroke-width="1.2" opacity="0">'
            f'<animate attributeName="y" values="98;24" dur="{dur:.1f}s" '
            f'begin="{begin:.1f}s" repeatCount="indefinite"/>'
            f'<animate attributeName="opacity" values="0;0.55;0.55;0" '
            f'keyTimes="0;0.15;0.8;1" dur="{dur:.1f}s" begin="{begin:.1f}s" '
            f'repeatCount="indefinite"/></rect>')

    # koi (front lane, left-to-right)
    koi1, _, _ = koi_sprite("#f2c14e", "#e76f51", "#fff3d6")
    parts.append(
        f'<g><animateTransform attributeName="transform" type="translate" '
        f'values="-80 200;340 200" dur="17s" begin="-6s" repeatCount="indefinite"/>'
        f'<g><animateTransform attributeName="transform" type="translate" '
        f'values="0 0;0 -5;0 0" dur="2.9s" repeatCount="indefinite"/>'
        f'<g transform="scale(2.7)">{sprite_rects(koi1)}</g></g></g>')

    # bio block
    parts.append(text(24, 308, "@GeltraxGT", 27, INK, "700"))
    parts.append(text(24, 332, "I build games, apps &amp; living worlds", 13, GREY))
    parts.append(rect(24, 352, 8, 8, ACCENT))
    parts.append(text(42, 360, "Agents do the heavy lifting", 14, INK, "600"))
    parts.append(text(42, 378, "I make the calls", 12, GREY))
    parts.append(rect(24, 396, 8, 8, TEAL))
    parts.append(text(42, 404, "Build. Ship. Repeat.", 14, INK, "600"))
    parts.append(text(42, 422, "building in public", 12, GREY))

    parts.append("</g>")
    parts.append(f'<rect width="{W}" height="{H}" rx="14" fill="none" '
                 f'stroke="{CARD_BORDER}"/>')
    parts.append("</svg>")
    return "".join(parts)


# ---------------------------------------------------------------- panel
# GeltraxGT-only showcase (owner direction 2026-12-12): every chip is a
# public GeltraxGT repo. Highlight = newest flagship (Restless Protocol).
# Mix: Restless Protocol, slate 10 (Kaleidoscope/Telegraph), slate 9 (Rotor),
# slate 6 (Kintsugi), Future Stack (Pulse), connections (Teleport),
# Crazy Concepts (CI Healer) and Skill-Info. Order wraps 3x3.
PROJECTS = ["Restless Protocol", "Kaleidoscope", "Telegraph",
            "Rotor", "Kintsugi", "Pulse",
            "Skill-Info", "Teleport RPC", "CI Healer"]
HIGHLIGHT = "Restless Protocol"


# Fixed 3x3 chip grid: every chip the same width, one uniform gap
# horizontally and vertically, block flush with the panel's right padding.
# (Variable-width chips wrapped raggedly: rows ended at different x with
# large dead space on the right.)
CHIP_COLS = 3
CHIP_GAP = 8
CHIP_H = 24
CHIP_FONT = 12


def panel_svg(data):
    rng = random.Random(20261212)
    W, H, PAD = 590, 450, 26
    inner = W - 2 * PAD
    cc = data["contributions"]
    parts = []
    parts.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
        f'viewBox="0 0 {W} {H}" role="img">')
    parts.append(f'<rect width="{W}" height="{H}" rx="14" fill="{CARD_BG}"/>')

    # --- Now building
    parts.append(text(PAD, 44, "Now building", 18, INK, "700"))
    parts.append(text(W - PAD, 44, "agents · protocols · restless protocol", 12, GREY,
                      anchor="end"))
    parts.append(text(PAD, 112, str(data["public_repos"]), 46, INK, "700"))
    parts.append(text(PAD, 132, "public repos", 12, GREY))

    chips_x0, chips_x1 = 128, W - PAD
    chip_w = (chips_x1 - chips_x0 - (CHIP_COLS - 1) * CHIP_GAP) / CHIP_COLS
    for i, name in enumerate(PROJECTS):
        col, row = i % CHIP_COLS, i // CHIP_COLS
        x = chips_x0 + col * (chip_w + CHIP_GAP)
        y = 58 + row * (CHIP_H + CHIP_GAP)
        hl = name == HIGHLIGHT
        dash = ' stroke-dasharray="4 3"' if hl else ""
        parts.append(
            f'<rect x="{x:.1f}" y="{y}" width="{chip_w:.1f}" height="{CHIP_H}" rx="7" '
            f'fill="{CHIP_BG}" stroke="{ORANGE if hl else CHIP_BORDER}"{dash}/>')
        parts.append(text(x + chip_w / 2, y + 16, name, CHIP_FONT,
                          ORANGE if hl else "#c9d4e0", anchor="middle"))

    parts.append(f'<line x1="{PAD}" y1="162" x2="{W - PAD}" y2="162" '
                 f'stroke="{CARD_BORDER}"/>')

    # --- GitHub last 12 months
    parts.append(text(PAD, 194, "GitHub, last 12 months", 18, INK, "700"))
    stats = [(f'{cc["total"]:,}', "contributions", 34, PAD),
             (f'{cc["commits"]:,}', "commits", 25, 218),
             (f'{cc["prs"]:,}', "pull requests", 25, 348),
             (f'{cc["issues"]:,}', "issues", 25, 478)]
    for value, label, size, sx in stats:
        parts.append(text(sx, 238, value, size, INK, "700"))
        parts.append(text(sx, 256, label, 12, GREY))

    # pixel contribution graph
    weeks = data["weeks"]
    cell, gap = 8, 2.16
    step = cell + gap
    gx, gy = PAD, 268
    bright = []
    for wi, week in enumerate(weeks):
        for day in week:
            x = gx + wi * step
            y = gy + day["weekday"] * step
            lvl = graph_level(day["count"])
            extra = ""
            if lvl >= 3 and rng.random() < 0.4:
                bright.append((x, y, lvl))
                continue
            parts.append(rect(x, y, cell, cell, GRAPH_RAMP[lvl], ' rx="1.5"'))
    for x, y, lvl in bright:
        dur = round(rng.uniform(2.4, 4.2), 1)
        begin = round(rng.uniform(-4, 0), 1)
        parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell}" height="{cell}" rx="1.5" '
            f'fill="{GRAPH_RAMP[lvl]}">'
            f'<animate attributeName="opacity" values="1;0.5;1" dur="{dur}s" '
            f'begin="{begin}s" repeatCount="indefinite"/></rect>')
    for label, wi in data["month_labels"]:
        parts.append(text(gx + wi * step, gy + 7 * step + 14, label, 11, GREY))

    # --- Languages
    ly = 376
    parts.append(text(PAD, ly, "Languages", 14, INK, "600"))
    langs = data["languages"]           # [(name, pct, colour)] sorted desc
    sq, sgap = 6, 1.5
    bx = PAD + 92
    squares = int((W - PAD - bx + sgap) // (sq + sgap))
    # allocate squares by share (largest remainder)
    raw = [pct / 100 * squares for _, pct, _ in langs]
    alloc = [int(r) for r in raw]
    for i in sorted(range(len(langs)), key=lambda i: -(raw[i] - alloc[i])):
        if sum(alloc) >= squares:
            break
        alloc[i] += 1
    sx = bx
    for (name, pct, colour), n in zip(langs, alloc):
        for _ in range(n):
            parts.append(rect(sx, ly - 9, sq, sq, colour))
            sx += sq + sgap
    # legend: top 9, 3 columns
    top = langs[:9]
    for i, (name, pct, colour) in enumerate(top):
        col, row = i % 3, i // 3
        lx = PAD + col * (inner // 3)
        yy = ly + 26 + row * 19
        parts.append(rect(lx, yy - 8, 8, 8, colour))
        parts.append(text(lx + 14, yy, f"{name} {pct:.1f}%", 11.5, "#c9d4e0"))

    parts.append(f'<rect width="{W}" height="{H}" rx="14" fill="none" '
                 f'stroke="{CARD_BORDER}"/>')
    parts.append("</svg>")
    return "".join(parts)


# ---------------------------------------------------------------- data
QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!, $cursor: String) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount weekday } }
      }
    }
    repositories(first: 100, after: $cursor, ownerAffiliations: OWNER,
                 isFork: false, privacy: PUBLIC) {
      totalCount
      pageInfo { hasNextPage endCursor }
      nodes {
        name
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
  }
}
"""


def merge_repo_pages(pages):
    """Merge paginated GraphQL responses into one, verifying that the
    fetched repository nodes cover totalCount exactly (language shares
    must span every public repo, not just the first page)."""
    first = pages[0]
    repos = first["data"]["user"]["repositories"]
    nodes = []
    for page in pages:
        nodes.extend(page["data"]["user"]["repositories"]["nodes"])
    if len(nodes) != repos["totalCount"]:
        raise ValueError(
            f"repository pagination incomplete: fetched {len(nodes)} of "
            f"{repos['totalCount']} public repos")
    repos["nodes"] = nodes
    return first


def fetch(token):
    today = datetime.datetime.now(datetime.timezone.utc).date()
    frm = today - datetime.timedelta(days=364)
    pages = []
    cursor = None
    while True:
        body = json.dumps({
            "query": QUERY,
            "variables": {"login": LOGIN,
                          "from": f"{frm.isoformat()}T00:00:00Z",
                          "to": f"{today.isoformat()}T23:59:59Z",
                          "cursor": cursor},
        }).encode()
        req = urllib.request.Request(
            "https://api.github.com/graphql", data=body, method="POST",
            headers={"Authorization": f"Bearer {token}",
                     "Content-Type": "application/json",
                     "User-Agent": "geltraxgt-panels"})
        with urllib.request.urlopen(req, timeout=30) as r:
            page = json.loads(r.read())
        if "errors" in page:
            return page
        pages.append(page)
        info = page["data"]["user"]["repositories"]["pageInfo"]
        if not info["hasNextPage"]:
            break
        cursor = info["endCursor"]
    return merge_repo_pages(pages)


def shape(raw):
    user = raw["data"]["user"]
    cc = user["contributionsCollection"]
    cal = cc["contributionCalendar"]
    weeks = []
    month_labels = []
    seen_months = []
    for wi, week in enumerate(cal["weeks"]):
        days = []
        for d in week["contributionDays"]:
            date = datetime.date.fromisoformat(d["date"])
            days.append({"date": d["date"], "count": d["contributionCount"],
                         "weekday": (date.weekday() + 1) % 7})
            key = (date.year, date.month)
            if key not in seen_months:
                seen_months.append(key)
                if date.month in (12, 3, 6, 9):
                    month_labels.append((date.strftime("%b"), wi))
        weeks.append(days)
    # keep Dec / Mar / Jun / Sep / Dec, drop duplicates closer than 6 cols
    labels = []
    for label, wi in month_labels:
        if labels and wi - labels[-1][1] < 6:
            continue
        labels.append((label, wi))
    repos = user["repositories"]
    if len(repos["nodes"]) != repos["totalCount"]:
        raise ValueError(
            f"repository data incomplete: {len(repos['nodes'])} nodes for "
            f"{repos['totalCount']} public repos (pagination required)")
    langs = {}
    for repo in repos["nodes"]:
        if repo.get("name") in LANGUAGE_EXCLUDE_REPOS:
            continue
        for e in repo["languages"]["edges"]:
            name = e["node"]["name"]
            entry = langs.setdefault(
                name, {"size": 0, "color": e["node"]["color"] or "#8b949e"})
            entry["size"] += e["size"]
    total = sum(v["size"] for v in langs.values()) or 1
    languages = sorted(
        ((name, v["size"] / total * 100, v["color"]) for name, v in langs.items()),
        key=lambda t: -t[1])
    return {
        "contributions": {
            "total": cal["totalContributions"],
            "commits": cc["totalCommitContributions"],
            "prs": cc["totalPullRequestContributions"],
            "issues": cc["totalIssueContributions"],
        },
        "weeks": weeks,
        "month_labels": labels,
        "languages": languages,
        "public_repos": user["repositories"]["totalCount"],
    }


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", help="render from a saved GraphQL response JSON")
    ap.add_argument("--out", default=os.path.join(ROOT, "assets"),
                    help="output directory for hero.svg / panel-v2.svg")
    args = ap.parse_args()

    if args.data:
        raw = json.load(open(args.data))
    else:
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        if not token:
            sys.exit("GITHUB_TOKEN not set (or pass --data snapshot.json)")
        raw = fetch(token)
    if "errors" in raw:
        sys.exit(f"GraphQL errors: {raw['errors']}")
    data = shape(raw)

    os.makedirs(args.out, exist_ok=True)
    changed = False
    for name, svg in [("hero.svg", hero_svg()), ("panel-v2.svg", panel_svg(data))]:
        path = os.path.join(args.out, name)
        old = open(path).read() if os.path.exists(path) else None
        if old != svg:
            open(path, "w").write(svg)
            changed = True
            print(f"wrote {path} ({len(svg)} bytes)")
        else:
            print(f"{name} unchanged")

    if changed:
        readme = os.path.join(ROOT, "README.md")
        if os.path.exists(readme):
            stamp = datetime.datetime.now(datetime.timezone.utc).strftime(
                "%Y%m%d%H%M")
            src = open(readme).read()
            new = re.sub(r"(assets/(?:hero|panel-v2)\.svg)\?v=\d+",
                         rf"\1?v={stamp}", src)
            if new != src:
                # Guard: the daily refresh may only bump the ?v=
                # cache-buster. If anything else would change, refuse
                # to write rather than restore/overwrite README content.
                norm = lambda s: re.sub(r"\?v=\d+", "?v=X", s)
                assert norm(new) == norm(src), \
                    "README changed beyond ?v= bump; refusing to write"
                open(readme, "w").write(new)
                print(f"bumped README panel version to {stamp}")


if __name__ == "__main__":
    main()
