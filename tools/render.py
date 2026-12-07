#!/usr/bin/env python3
"""Render the profile from data/projects.json.

    python3 tools/render.py          write assets/*.svg and README.md
    python3 tools/render.py --check  exit 1 if any output is out of date

Needs fontTools (pip install fonttools). Every piece of text is drawn as outlines
from Pixelify Sans (tools/fonts, OFL) and every icon comes from Pixelarticons
(tools/icons, MIT), upscaled once with Scale2x, so the SVGs look the same on any machine and need no fonts.
Numbers are derived from the data: the level is the count of public projects and
each attribute counts the projects tagged with that skill.
"""
import json
import os
import re
import sys
from html import escape

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")

INK = "#0b0d26"      # frame lines
BEVEL = "#e9e2cc"    # frame bevel
GROUND = "#1b1e3f"   # window ground
PANEL = "#262b5c"    # inset slots
SLOT_LINE = "#4a5096"
TEXT = "#f1ecdc"
MUTED = "#b3b7e0"
GOLD = "#f2c14e"
MINT = "#79dcb6"
EMPTY = "#353b74"

U = 3                # one frame pixel
PAD = 4 * U + 21     # frame (3U) plus inner margin
CARD = 372           # two cards side by side fit GitHub's profile column


class Face:
    def __init__(self, name):
        font = TTFont(os.path.join(TOOLS, "fonts", f"PixelifySans-{name}.ttf"))
        self.key = name[0].lower()
        self.upm = font["head"].unitsPerEm
        self.cmap = font.getBestCmap()
        self.glyphs = font.getGlyphSet()
        self.hmtx = font["hmtx"]

    def glyph(self, ch):
        return self.cmap.get(ord(ch)) or self.cmap[ord("?")]

    def width(self, text, size):
        return sum(self.hmtx[self.glyph(c)][0] for c in text) * size / self.upm

    def outline(self, name):
        pen = SVGPathPen(self.glyphs)
        self.glyphs[name].draw(pen)
        return pen.getCommands()


REGULAR, BOLD = Face("Regular"), Face("Bold")


def icon_cells(name):
    """Pixelarticons draw on a 24x24 grid with straight edges: rasterize at cell centres (nonzero rule)."""
    with open(os.path.join(TOOLS, "icons", f"{name}.svg"), encoding="utf-8") as f:
        d = " ".join(re.findall(r'\sd="([^"]+)"', f.read()))
    polys, cur, x, y, start = [], [], 0.0, 0.0, (0.0, 0.0)
    for cmd, args in re.findall(r"([MmLlHhVvZz])([^MmLlHhVvZz]*)", d):
        nums = [float(n) for n in re.findall(r"-?\d*\.?\d+", args)]
        if cmd in "Zz":
            if cur:
                polys.append(cur)
            cur, (x, y) = [], start
            continue
        step = 1 if cmd in "HhVv" else 2
        for i in range(0, len(nums), step):
            if cmd in "Mm":
                nx, ny = (x + nums[i], y + nums[i + 1]) if cmd == "m" else (nums[i], nums[i + 1])
                if i == 0:
                    if cur:
                        polys.append(cur)
                    cur, start = [(nx, ny)], (nx, ny)
                else:
                    cur.append((nx, ny))
                x, y = nx, ny
            elif cmd in "Ll":
                x, y = (x + nums[i], y + nums[i + 1]) if cmd == "l" else (nums[i], nums[i + 1])
                cur.append((x, y))
            elif cmd in "Hh":
                x = x + nums[i] if cmd == "h" else nums[i]
                cur.append((x, y))
            else:
                y = y + nums[i] if cmd == "v" else nums[i]
                cur.append((x, y))
    if cur:
        polys.append(cur)

    def winding(px, py):
        wn = 0
        for poly in polys:
            for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
                if y1 <= py < y2 and (x2 - x1) * (py - y1) - (px - x1) * (y2 - y1) > 0:
                    wn += 1
                elif y2 <= py < y1 and (x2 - x1) * (py - y1) - (px - x1) * (y2 - y1) < 0:
                    wn -= 1
        return wn

    return {(c, r) for r in range(24) for c in range(24) if winding(c + 0.5, r + 0.5)}


def scale2x(cells, n):
    """Scale2x (EPX): double the grid, smoothing staircase diagonals; the classic pixel-art upscaler."""
    out = set()
    for y in range(n):
        for x in range(n):
            p = (x, y) in cells
            a, b, c, d = (x, y - 1) in cells, (x + 1, y) in cells, (x - 1, y) in cells, (x, y + 1) in cells
            e0 = a if (c == a and c != d and a != b) else p
            e1 = b if (a == b and a != c and b != d) else p
            e2 = c if (d == c and d != b and c != a) else p
            e3 = d if (b == d and b != a and d != c) else p
            for (dx, dy), on in (((0, 0), e0), ((1, 0), e1), ((0, 1), e2), ((1, 1), e3)):
                if on:
                    out.add((2 * x + dx, 2 * y + dy))
    return out


def icon_path(name):
    """Path of the icon on a 48x48 grid after one Scale2x pass, one subpath per horizontal run.
    A second pass breaks up the diagonals, so one is the limit."""
    cells, n = scale2x(icon_cells(name), 24), 48
    runs = []
    for y in range(n):
        x = 0
        while x < n:
            if (x, y) in cells:
                start = x
                while (x, y) in cells:
                    x += 1
                runs.append(f"M{start} {y}h{x - start}v1h{start - x}z")
            x += 1
    return "".join(runs)


class Doc:
    """One SVG: collects glyph and icon definitions so each is written once."""

    def __init__(self, w, h, label):
        self.w, self.h, self.label = w, h, label
        self.defs, self.body = {}, []

    def text(self, s, x, y, size, color, face=REGULAR, anchor="start"):
        if anchor != "start":
            x -= face.width(s, size) / (2 if anchor == "middle" else 1)
        k = size / face.upm
        uses, adv = [], 0
        for ch in s:
            g = face.glyph(ch)
            if ch != " ":
                gid = f"{face.key}-{re.sub(r'[^A-Za-z0-9]', '_', g)}"
                if gid not in self.defs:
                    self.defs[gid] = f'<path id="{gid}" d="{face.outline(g)}"/>'
                uses.append(f'<use href="#{gid}" x="{adv}"/>')
            adv += face.hmtx[g][0]
        self.body.append(f'<g fill="{color}" transform="translate({x:.1f} {y:.1f}) scale({k:.5f} {-k:.5f})">{"".join(uses)}</g>')

    def para(self, s, x, y, size, color, width, face=REGULAR, leading=1.4):
        """Wrapped text; returns the y below the last line."""
        line = ""
        for word in s.split():
            trial = f"{line} {word}".strip()
            if line and face.width(trial, size) > width:
                self.text(line, x, y, size, color, face)
                y += size * leading
                line = word
            else:
                line = trial
        if line:
            self.text(line, x, y, size, color, face)
            y += size * leading
        return y

    def icon(self, name, x, y, scale, color):
        """Icon drawn 24*scale px wide from its 48x48 Scale2x upscale."""
        iid = f"i-{name}"
        if iid not in self.defs:
            self.defs[iid] = f'<path id="{iid}" d="{icon_path(name)}"/>'
        unit = scale / 2
        crisp = ' shape-rendering="crispEdges"' if unit == int(unit) else ""
        self.body.append(f'<use href="#{iid}" fill="{color}" transform="translate({x:.0f} {y:.0f}) scale({unit:g})"{crisp}/>')

    def rect(self, x, y, w, h, fill):
        self.body.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="{fill}" shape-rendering="crispEdges"/>')

    def svg(self):
        label = escape(self.label, quote=True)
        h = round(self.h)
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {h}" width="{self.w}" '
                f'height="{h}" role="img" aria-label="{label}"><title>{label}</title>'
                f'<defs>{"".join(self.defs.values())}</defs>{window(self.w, h)}{"".join(self.body)}</svg>\n')


def notched(x, y, w, h, n):
    return (f"{x + n},{y} {x + w - n},{y} {x + w - n},{y + n} {x + w},{y + n} {x + w},{y + h - n} "
            f"{x + w - n},{y + h - n} {x + w - n},{y + h} {x + n},{y + h} {x + n},{y + h - n} "
            f"{x},{y + h - n} {x},{y + n} {x + n},{y + n}")


def window(w, h):
    """Pixel window: dark line, warm bevel, dark line, ground; notched corners."""
    layers = [(0, INK), (U, BEVEL), (2 * U, INK), (3 * U, GROUND)]
    return "".join(f'<polygon points="{notched(i, i, w - 2 * i, h - 2 * i, U)}" fill="{c}" shape-rendering="crispEdges"/>'
                   for i, c in layers)


def level(data):
    return len(data["projects"])


def counts(data):
    return {k: sum(k in p["skills"] for p in data["projects"]) for k in data["skills"]}


# ---------------------------------------------------------------- windows

def emblem(doc, x, y, scale):
    """Pixelarticons shield with the X0 monogram set inside it."""
    doc.icon("shield", x, y, scale, GOLD)
    doc.text("X0", x + 12 * scale, y + 11.8 * scale, 7 * scale, TEXT, BOLD, anchor="middle")


def header(data, narrow):
    lv = level(data)
    label = (f"{data['name']} ({data['handle']}), {data['class']}, level {lv}. {data['tagline']} "
             f"Speaks {data['languages'].replace(' · ', ', ')}.")
    if not narrow:
        w = 768
        doc = Doc(w, 0, label)
        emblem(doc, PAD - 6, PAD - 6, 7)
        x = PAD + 168 + 26
        doc.text(data["name"], x, PAD + 34, 40, TEXT, BOLD)
        doc.text(data["handle"], x, PAD + 70, 20, GOLD, BOLD)
        doc.text(f"  ·  {data['class']}  ·  Level {lv}", x + BOLD.width(data["handle"], 20), PAD + 70, 20, MUTED)
        y = doc.para(data["tagline"], x, PAD + 106, 18, TEXT, w - x - PAD)
        doc.icon("languages", x, y - 4, 1, MUTED)
        doc.text(data["languages"], x + 32, y + 13, 17, MUTED)
        doc.h = max(y + 30, PAD + 190) + PAD - 10
        return doc
    doc = Doc(CARD, 0, label)
    emblem(doc, PAD - 4, PAD - 4, 4)
    x = PAD + 96 + 14
    first, last = data["name"].split(" ", 1)
    doc.text(first, x, PAD + 30, 27, TEXT, BOLD)
    doc.text(last, x, PAD + 62, 27, TEXT, BOLD)
    doc.text(data["handle"], x, PAD + 90, 16, GOLD, BOLD)
    y = PAD + 122
    doc.text(f"{data['class']}  ·  Level {lv}", PAD, y, 17, MUTED)
    y = doc.para(data["tagline"], PAD, y + 30, 16, TEXT, CARD - 2 * PAD)
    doc.icon("languages", PAD, y - 4, 1, MUTED)
    doc.text(data["languages"], PAD + 32, y + 13, 16, MUTED)
    doc.h = y + 30 + PAD - 10
    return doc


def attributes(data, h=None):
    c, total = counts(data), level(data)
    rows = sorted(data["skills"].items(), key=lambda kv: -c[kv[0]])
    label = "Attributes, counted from the public projects: " + "; ".join(
        f"{s['name']} {c[k]} of {total}" for k, s in rows) + "."
    doc = Doc(CARD, 0, label)
    doc.text("Attributes", PAD, PAD + 18, 21, GOLD, BOLD)
    y = PAD + 46
    name_w = max(REGULAR.width(s["name"], 16) for s in data["skills"].values())
    bx = PAD + 32 + name_w + 14
    gap = 2
    cell = int((CARD - PAD - 24 - bx + gap) / total) - gap
    for k, s in rows:
        doc.icon(s["icon"], PAD, y - 2, 1, MUTED)
        doc.text(s["name"], PAD + 32, y + 15, 16, TEXT)
        for i in range(total):
            doc.rect(bx + i * (cell + gap), y + 3, cell, 15, GOLD if i < c[k] else EMPTY)
        doc.text(str(c[k]), CARD - PAD, y + 16, 17, GOLD, BOLD, anchor="end")
        y += 32
    y = doc.para(f"Each bar counts the projects that use the skill, out of {total} public projects.",
                 PAD, y + 16, 13, MUTED, CARD - 2 * PAD)
    doc.h = max(h or 0, y + PAD - 14)
    return doc


def inventory(data, h=None):
    label = "Inventory: " + ", ".join(data["inventory"]) + "."
    doc = Doc(CARD, 0, label)
    doc.text("Inventory", PAD, PAD + 18, 21, GOLD, BOLD)
    sw, sh, gap = (CARD - 2 * PAD - 10) / 2, 38, 10
    for i, item in enumerate(data["inventory"]):
        x = PAD + (i % 2) * (sw + gap)
        y = PAD + 40 + (i // 2) * (sh + gap)
        doc.rect(x, y, sw, sh, SLOT_LINE)
        doc.rect(x + 2, y + 2, sw - 4, sh - 4, PANEL)
        doc.text(item, x + sw / 2, y + 25, 16, TEXT, anchor="middle")
    rows = (len(data["inventory"]) + 1) // 2
    doc.h = max(h or 0, PAD + 40 + rows * (sh + gap) + PAD - 14)
    return doc


def section(title, icon):
    doc = Doc(CARD, 66, title)
    x = (CARD - BOLD.width(title, 21) - 34) / 2
    doc.icon(icon, x, 21, 1, GOLD)
    doc.text(title, x + 34, 41, 21, TEXT, BOLD)
    return doc


def main_quest(p, h=None):
    label = f"{p['name']}: {p['pitch']} Feat: {p['fact']}. Built with {p['stack'].replace(' · ', ', ')}. {p['action']} it live."
    doc = Doc(CARD, 0, label)
    doc.icon(p["icon"], PAD, PAD, 2, GOLD)
    x = PAD + 48 + 14
    y = doc.para(p["name"], x, PAD + 18, 20, TEXT, CARD - x - PAD, BOLD, 1.2)
    doc.icon("play", x - 4, y - 14, 1, MINT)
    doc.text(f"{p['action']} live", x + 20, y + 3, 16, MINT, BOLD)
    y = max(y + 22, PAD + 64) + 8
    y = doc.para(p["pitch"], PAD, y, 16, TEXT, CARD - 2 * PAD)
    doc.icon("trophy", PAD - 4, y - 8, 1, GOLD)
    y = doc.para(p["fact"], PAD + 26, y + 8, 15, GOLD, CARD - 2 * PAD - 26)
    doc.text(p["stack"], PAD, y + 8, 14, MUTED)
    doc.h = max(h or 0, y + 8 + PAD - 4)
    return doc


def side_quest(name, icon, text, label, h=None):
    doc = Doc(CARD, 0, label)
    doc.icon(icon, PAD, PAD, 2, GOLD)
    x = PAD + 48 + 14
    size = 19
    while BOLD.width(name, size) > CARD - x - PAD - 28:
        size -= 0.5
    doc.text(name, x, PAD + 17, size, TEXT, BOLD)
    doc.icon("external-link", CARD - PAD - 20, PAD - 4, 1, MINT)
    y = doc.para(text, x, PAD + 42, 15, MUTED, CARD - x - PAD - 8)
    doc.h = max(h or 0, y + PAD - 18, PAD * 2 + 48)
    return doc


def contact(icon, name, value, label):
    doc = Doc(CARD, PAD * 2 + 48, label)
    doc.icon(icon, PAD, PAD, 2, GOLD)
    x = PAD + 48 + 14
    doc.text(name, x, PAD + 19, 19, TEXT, BOLD)
    doc.icon("external-link", CARD - PAD - 20, PAD - 4, 1, MINT)
    doc.text(value, x, PAD + 44, 15, MUTED)
    return doc


# ---------------------------------------------------------------- page

def build(data):
    out = {}

    def put(name, doc):
        out[f"assets/{name}.svg"] = doc.svg()

    put("header", header(data, False))
    put("header-narrow", header(data, True))
    h = max(attributes(data).h, inventory(data).h)
    put("attributes", attributes(data, h))
    put("inventory", inventory(data, h))
    put("section-main", section("Main quests", "sword"))
    put("section-side", section("Side quests", "map"))
    put("section-contact", section("Contact", "mail"))

    main = [p for p in data["projects"] if p["kind"] == "main"]
    side = [p for p in data["projects"] if p["kind"] == "side"]
    for i in range(0, len(main), 2):
        pair = main[i:i + 2]
        mh = max(main_quest(p).h for p in pair)
        for p in pair:
            put(f"quest-{p['id']}", main_quest(p, mh))
    cards = [(p["id"], p["name"], p["icon"], p["pitch"], f"{p['name']}: {p['pitch']}", p["url"]) for p in side]
    cards.append(("now", "Now forging", "tools", data["now"] + ".", f"Now forging: {data['now']}.",
                  "https://github.com/UNKNOWN-X0/The-Long-Table"))
    for j in range(0, len(cards), 2):
        pair = cards[j:j + 2]
        sh = max(side_quest(n, i, t, l).h for _, n, i, t, l, _ in pair)
        for cid, n, i, t, l, _ in pair:
            put(f"side-{cid}", side_quest(n, i, t, l, sh))
    c = data["contact"]
    put("contact-linkedin", contact("linkedin", "LinkedIn", c["linkedin_label"], f"LinkedIn: {c['linkedin_label']}"))
    put("contact-email", contact("mail", "Email", c["email"], f"Email: {c['email']}"))

    def alt(name):
        return re.search(r'aria-label="([^"]*)"', out[f"assets/{name}.svg"]).group(1)

    def img(name, href=None):
        tag = f'<img src="assets/{name}.svg" width="{CARD}" alt="{alt(name)}">'
        return f'<a href="{href}">{tag}</a>' if href else tag

    def row(*items):
        return ['<p align="center">', *items, "</p>"]

    lines = ["<!-- Generated by tools/render.py from data/projects.json. Edit those, not this file. -->"]
    lines += row('<picture><source media="(max-width: 600px)" srcset="assets/header-narrow.svg">'
                 f'<img src="assets/header.svg" width="768" alt="{alt("header")}"></picture>')
    lines += row(img("attributes"), img("inventory"))
    lines += row(img("section-main"))
    lines += row(*[img(f"quest-{p['id']}", p["url"]) for p in main])
    lines += row(img("section-side"))
    lines += row(*[img(f"side-{cid}", url) for cid, *_, url in cards])
    lines += row(img("section-contact"))
    lines += row(img("contact-linkedin", c["linkedin"]), img("contact-email", f"mailto:{c['email']}"))
    out["README.md"] = "\n".join(lines) + "\n"
    return out


def main(check):
    with open(os.path.join(ROOT, "data", "projects.json"), encoding="utf-8") as f:
        data = json.load(f)
    outputs = build(data)
    stale = []
    for rel, text in outputs.items():
        path = os.path.join(ROOT, rel)
        have = open(path, encoding="utf-8").read() if os.path.exists(path) else None
        if have != text:
            stale.append(rel)
            if not check:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)
    assets = os.path.join(ROOT, "assets")
    extra = [f"assets/{f}" for f in sorted(os.listdir(assets)) if f"assets/{f}" not in outputs] if os.path.isdir(assets) else []
    if check and (stale or extra):
        print("out of date: " + ", ".join(stale + [f"{f} (unused)" for f in extra]) + " (run python3 tools/render.py)")
        return 1
    print(f"{len(stale)} file(s) written" if stale else "current: all outputs")
    return 0


if __name__ == "__main__":
    sys.exit(main("--check" in sys.argv[1:]))
