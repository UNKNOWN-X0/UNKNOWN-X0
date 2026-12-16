#!/usr/bin/env python3
"""Render the profile from data/projects.json.

    python3 tools/render.py          write assets/*.svg and README.md
    python3 tools/render.py --check  exit 1 if any output is out of date

Needs fontTools (pip install fonttools). Every image is rendered twice, light and dark, and
the README lets GitHub pick by colour scheme. Every piece of text is drawn as outlines
from Jersey 10 and Space Grotesk (tools/fonts, OFL) and every icon comes from HackerNoon's Pixel Icon Library
(tools/icons, MIT) drawn at whole-pixel scale, so the SVGs look the same on any machine and need no fonts.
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

# Colour roles per theme, paired one to one: white <-> black, royal blue <-> crimson,
# gold <-> silver; every role that is royal by day is crimson by night, every gold one silver.
# (OKLCH-derived; text pairs pass WCAG AA on GitHub's page colours,
# #ffffff light and #0d1117 dark; deco and icon colours pass 3:1). The images have no
# ground of their own, so they sit on GitHub's page in either theme.
THEMES = {
    "light": dict(text="#111e3b", muted="#4d5b77", accent="#214bc9", action="#214bc9", icon="#214bc9",
                  deco="#b88000", feat="#8e6201", empty="#e3e9f5", line="#c1d1f3", mono="#214bc9"),
    "dark": dict(text="#e9ebee", muted="#adb1b7", accent="#ef656b", action="#ef656b", icon="#ef656b",
                 deco="#b9bec4", feat="#b9bec4", empty="#2a2e33", line="#35383d", mono="#ef656b"),
}
C = dict(THEMES["light"])  # the theme being rendered; build() switches it

PAD = 16             # inner margin of every image
CARD = 382           # two cards and GitHub's gap between images span WIDE
WIDE = 768
INSET = 12           # empty margin each side of every image: a gutter between card columns


class Face:
    def __init__(self, file, key):
        font = TTFont(os.path.join(TOOLS, "fonts", file))
        self.key = key
        self.upm = font["head"].unitsPerEm
        self.cmap = font.getBestCmap()
        self.glyphs = font.getGlyphSet()
        self.hmtx = font["hmtx"]
        self.cap = font["OS/2"].sCapHeight / self.upm  # cap height per 1 px of font size

    def glyph(self, ch):
        return self.cmap.get(ord(ch)) or self.cmap[ord("?")]

    def width(self, text, size):
        return sum(self.hmtx[self.glyph(c)][0] for c in text) * size / self.upm

    def outline(self, name):
        pen = SVGPathPen(self.glyphs)
        self.glyphs[name].draw(pen)
        return pen.getCommands()


DISPLAY = Face("Jersey10-Regular.ttf", "d")       # name, headings, card titles
REGULAR = Face("SpaceGrotesk-Regular.ttf", "r")   # body text
SEMI = Face("SpaceGrotesk-SemiBold.ttf", "s")     # emphasis in body text


def icon_shapes(name):
    """The icon's own <path>, <polygon> and <rect> elements. Both icon sets draw on a 24x24 grid with
    whole-pixel coordinates, so they are embedded as they are: no rasterizing, no upscaler."""
    with open(os.path.join(TOOLS, "icons", f"{name}.svg"), encoding="utf-8") as f:
        src = f.read()
    inner = re.search(r"<svg[^>]*>(.*)</svg>", src, re.S).group(1)
    assert re.fullmatch(r"\s*(<(path|polygon|rect)\s[^>]*/>\s*)+", inner), f"icon {name}: unexpected markup"
    return re.sub(r'\s(fill|id|class)="[^"]*"', "", inner).strip()


def wrap(s, size, width, face=None):
    """Lines of s that fit in width at this size."""
    face = face or REGULAR
    lines, line = [], ""
    for word in s.split():
        trial = f"{line} {word}".strip()
        if line and face.width(trial, size) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    return lines + [line] if line else lines


class Doc:
    """One SVG: collects glyph and icon definitions so each is written once."""

    def __init__(self, w, h, label):
        self.w, self.h, self.label = w, h, label
        self.cw = w - 2 * INSET  # content width; layout draws from x=0 to cw
        self.defs, self.body = {}, []

    def text(self, s, x, y, size, color, face=None, anchor="start"):
        face = face or REGULAR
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

    def para(self, s, x, y, size, color, width, face=None, leading=1.4):
        """Wrapped text; returns the y below the last line."""
        for line in wrap(s, size, width, face):
            self.text(line, x, y, size, color, face)
            y += size * leading
        return y

    def icon(self, name, x, y, scale, color):
        """Icon drawn 24*scale px wide; whole-number scales keep every pixel crisp."""
        iid = "i-" + name.replace("/", "-")
        if iid not in self.defs:
            self.defs[iid] = f'<g id="{iid}">{icon_shapes(name)}</g>'
        assert scale == int(scale), f"icon {name}: scale {scale} must be a whole number"
        self.body.append(f'<use href="#{iid}" fill="{color}" transform="translate({x:.0f} {y:.0f}) scale({scale:g})" shape-rendering="crispEdges"/>')

    def rect(self, x, y, w, h, fill):
        self.body.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="{fill}" shape-rendering="crispEdges"/>')

    def svg(self):
        label = escape(self.label, quote=True)
        h = round(self.h)
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {h}" width="{self.w}" '
                f'height="{h}" role="img" aria-label="{label}"><title>{label}</title>'
                f'<defs>{"".join(self.defs.values())}</defs>'
                f'<g transform="translate({INSET} 0)">{"".join(self.body)}</g></svg>\n')


def level(data):
    return len(data["projects"])


def counts(data):
    return {k: sum(k in p["skills"] for p in data["projects"]) for k in data["skills"]}


# ---------------------------------------------------------------- windows

def mid(cy, size, face):
    """Baseline that centres a line's capitals on the height cy (icons are centred on their grid)."""
    return cy + face.cap * size / 2


def labelled(doc, icon, x, cy, size, text, color, face=None, icon_color=None, gap=8):
    """A 24 px icon with one line of text beside it, both centred on cy."""
    face = face or REGULAR
    doc.icon(icon, x, cy - 12, 1, icon_color or C["icon"])
    doc.text(text, x + 24 + gap, mid(cy, size, face), size, color, face)


def emblem(doc, x, y, scale, motion=False):
    """Streamline's quartered Protect Guard shield (tools/icons/emblem, 21x21 grid) with X and 0
    centred in its two open quarters, which run columns 11-15 / rows 4-9 and columns 5-9 / rows 10-15."""
    start = len(doc.body)
    doc.icon("emblem/shield", x, y, scale, C["deco"])
    size = 7 * scale
    for ch, cx, cy in (("X", 13.5, 7.0), ("0", 7.5, 13.0)):
        doc.text(ch, x + cx * scale, y + mid(cy * scale, size, DISPLAY), size, C["mono"], DISPLAY, anchor="middle")
    if motion:
        artwork = "".join(doc.body[start:])
        doc.body[start:] = [f'<g>{artwork}<animateTransform attributeName="transform" type="translate" '
                            'values="0 0;0 -2;0 0" dur="8s" calcMode="spline" keyTimes="0;0.5;1" '
                            'keySplines="0.42 0 0.58 1;0.42 0 0.58 1" repeatCount="indefinite"/>'
                            '</g>']


def rule(doc, y, block=True):
    """Hairline across the image, with a pixel block at its left end on headings: the only frame there is."""
    doc.rect(0, y, doc.cw, 2, C["line"])
    if block:
        doc.rect(0, y - 2, 6, 6, C["deco"])


def header(data, narrow, motion=False):
    lv = level(data)
    label = (f"{data['name']} ({data['handle']}), {data['class']}, level {lv}. {data['tagline']} "
             f"Speaks {data['languages'].replace(' · ', ', ')}.")
    rest = f"  ·  {data['class']}  ·  Level {lv}"
    if not narrow:
        doc = Doc(WIDE, 0, label)
        top = PAD
        emblem(doc, 0, top, 8, motion)
        x = 168 + 32
        name_base = top + DISPLAY.cap * 60          # name capitals start level with the shield top
        doc.text(data["name"], x, name_base, 60, C["text"], DISPLAY)
        y = name_base + 34
        doc.text(data["handle"], x, y, 19, C["accent"], SEMI)
        doc.text(rest, x + SEMI.width(data["handle"], 19), y, 19, C["muted"])
        y = doc.para(data["tagline"], x, y + 34, 17, C["text"], doc.cw - x, leading=1.5)
        labelled(doc, "translate", x, y + 2, 16, data["languages"], C["muted"])
        doc.h = max(y + 14, top + 168) + PAD
        return doc
    doc = Doc(CARD, 0, label)
    top = PAD
    emblem(doc, 0, top, 4, motion)
    x = 84 + 18
    gap = (84 - 2 * DISPLAY.cap * 38) / 3            # two name lines spread evenly over the shield height
    doc.text(data["name"].split(" ", 1)[0], x, top + gap + DISPLAY.cap * 38, 38, C["text"], DISPLAY)
    doc.text(data["name"].split(" ", 1)[1], x, top + 84 - gap, 38, C["text"], DISPLAY)
    y = top + 84 + 34
    doc.text(data["handle"], 0, y, 17, C["accent"], SEMI)
    doc.text(rest, SEMI.width(data["handle"], 17), y, 17, C["muted"])
    y = doc.para(data["tagline"], 0, y + 30, 16, C["text"], doc.cw, leading=1.5)
    labelled(doc, "translate", 0, y + 2, 15, data["languages"], C["muted"])
    doc.h = y + 14 + PAD
    return doc


def heading(doc, title, y):
    """Rule, then a window heading; returns the y where content starts."""
    rule(doc, y)
    doc.text(title, 0, y + 22 + DISPLAY.cap * 30, 30, C["accent"], DISPLAY)
    return y + 22 + DISPLAY.cap * 30 + 22


ROW = 32  # attribute and inventory row pitch


def attributes(data, h=None):
    c, total = counts(data), level(data)
    rows = sorted(data["skills"].items(), key=lambda kv: -c[kv[0]])
    label = "Attributes, counted from the public projects: " + "; ".join(
        f"{s['name']} {c[k]} of {total}" for k, s in rows) + "."
    doc = Doc(CARD, 0, label)
    y = heading(doc, "Attributes", PAD)
    name_w = max(REGULAR.width(s["name"], 15) for s in data["skills"].values())
    bx = 32 + name_w + 14
    gap, bar = 2, 14
    cell = int((doc.cw - 24 - bx + gap) / total) - gap
    for k, s in rows:
        cy = y + ROW / 2
        labelled(doc, s["icon"], 0, cy, 15, s["name"], C["text"])
        for i in range(total):
            doc.rect(bx + i * (cell + gap), cy - bar / 2, cell, bar, C["deco"] if i < c[k] else C["empty"])
        doc.text(str(c[k]), doc.cw, mid(cy, 16, SEMI), 16, C["text"], SEMI, anchor="end")
        y += ROW
    y = doc.para(f"Each bar counts the projects that use the skill, out of {total} public projects.",
                 0, y + 22, 13, C["muted"], doc.cw)
    doc.h = max(h or 0, y)
    return doc


def inventory(data, h=None):
    label = "Inventory: " + ", ".join(data["inventory"]) + "."
    doc = Doc(CARD, 0, label)
    y0 = heading(doc, "Inventory", PAD)
    sw, sh, gap = (doc.cw - 10) / 2, ROW - 4, 4      # rows share the attribute pitch
    for i, item in enumerate(data["inventory"]):
        x = (i % 2) * (sw + gap * 2.5)
        y = y0 + (i // 2) * ROW + 2
        doc.rect(x, y, sw, sh, C["line"])
        doc.rect(x + 2, y + 2, sw - 4, sh - 4, C["empty"])
        doc.text(item, x + sw / 2, mid(y + sh / 2, 15, REGULAR), 15, C["text"], anchor="middle")
    rows = (len(data["inventory"]) + 1) // 2
    doc.h = max(h or 0, y0 + rows * ROW)
    return doc


def section(title, icon, width=WIDE):
    doc = Doc(width, 76, title)
    rule(doc, 20)
    labelled(doc, icon, 0, 52, 34, title, C["text"], DISPLAY, C["accent"], gap=10)
    return doc


ICON_TOP = 22  # card icon top, below the card rule at y=0


def card_head(doc, icon):
    """Rule, then the 48 px icon; returns (title x, title baseline) with the title's capitals
    starting level with the icon's drawn top (its grid leaves one pixel, 2 px at 2x)."""
    rule(doc, 0, block=False)
    doc.icon(icon, 0, ICON_TOP, 2, C["icon"])
    return 48 + 16, ICON_TOP + 2


TITLE, PITCH, FACT = 28, 15, 14   # main quest type sizes
QUEST_CW = CARD - 2 * INSET


def quest_lines(p):
    """How many lines each block of a main quest needs; a row's cards share the maximum."""
    x = 48 + 16
    return {"title": len(wrap(p["name"], TITLE, QUEST_CW - x, DISPLAY)),
            "pitch": len(wrap(p["pitch"], PITCH, QUEST_CW)),
            "fact": len(wrap(p["fact"], FACT, QUEST_CW - 30))}


def main_quest(p, grid=None):
    """Title, action, pitch, feat and stack, each starting on the row's shared line so the two
    cards of a row read across: a block shorter than its neighbour leaves the space below it."""
    label = f"{p['name']}: {p['pitch']} Feat: {p['fact']}. Built with {p['stack'].replace(' · ', ', ')}. {p['action']} it live."
    grid = grid or quest_lines(p)
    doc = Doc(CARD, 0, label)
    x, top = card_head(doc, p["icon"])
    base = top + DISPLAY.cap * TITLE
    doc.para(p["name"], x, base, TITLE, C["text"], doc.cw - x, DISPLAY, 1.0)
    cy = base + (grid["title"] - 1) * TITLE + 24               # action line, 24 px below the last title line
    labelled(doc, "play", x - 3, cy, 15, f"{p['action']} live", C["action"], SEMI, C["action"], gap=4)
    y = max(cy + 12, ICON_TOP + 48) + 28
    doc.para(p["pitch"], 0, y, PITCH, C["text"], doc.cw, leading=1.5)
    y += grid["pitch"] * PITCH * 1.5 + 8
    doc.icon("trophy", 0, y - REGULAR.cap * FACT / 2 - 12, 1, C["deco"])
    doc.para(p["fact"], 30, y, FACT, C["feat"], doc.cw - 30, leading=1.5)
    y += grid["fact"] * FACT * 1.5
    doc.text(p["stack"], 0, y + 6, 13, C["muted"])
    doc.h = y + 6 + PAD + 8
    return doc


def side_title(doc, name, x, top):
    """Title beside the icon, shrunk to clear the link mark, with the mark centred on its capitals."""
    size = 26
    while DISPLAY.width(name, size) > doc.cw - x - 32:
        size -= 0.5
    base = top + DISPLAY.cap * size
    doc.text(name, x, base, size, C["text"], DISPLAY)
    doc.icon("external-link", doc.cw - 24, base - DISPLAY.cap * size / 2 - 12, 1, C["action"])
    return base


def side_quest(name, icon, text, label, h=None):
    doc = Doc(CARD, 0, label)
    x, top = card_head(doc, icon)
    base = side_title(doc, name, x, top)
    y = doc.para(text, x, base + 26, 14, C["muted"], doc.cw - x, leading=1.5)
    doc.h = max(h or 0, y + PAD - 6, ICON_TOP + 48 + PAD)
    return doc


def contact(icon, name, value, label):
    doc = Doc(CARD, ICON_TOP + 48 + PAD + 4, label)
    x, top = card_head(doc, icon)
    base = side_title(doc, name, x, top)
    doc.text(value, x, ICON_TOP + 46, 14, C["muted"])   # value sits on the icon's bottom edge
    return doc


# ---------------------------------------------------------------- page

def pages(data):
    """Every image for the current theme, keyed by name."""
    docs = {"header": header(data, False), "header-narrow": header(data, True)}
    docs["header-motion"] = header(data, False, motion=True)
    docs["header-narrow-motion"] = header(data, True, motion=True)
    h = max(attributes(data).h, inventory(data).h)
    docs["attributes"], docs["inventory"] = attributes(data, h), inventory(data, h)
    for key, title, icon in (("main", "Main quests", "flag"), ("side", "Side quests", "location-pin"),
                             ("contact", "Contact", "envelope")):
        docs[f"section-{key}"] = section(title, icon)
        docs[f"section-{key}-narrow"] = section(title, icon, CARD)  # phones: full-size type
    main = [p for p in data["projects"] if p["kind"] == "main"]
    for i in range(0, len(main), 2):
        pair = main[i:i + 2]
        grid = {k: max(quest_lines(p)[k] for p in pair) for k in ("title", "pitch", "fact")}
        for p in pair:
            docs[f"quest-{p['id']}"] = main_quest(p, grid)
            docs[f"quest-{p['id']}-solo"] = main_quest(p)  # phones: one column, no neighbour to line up with
    cards = side_cards(data)
    for j in range(0, len(cards), 2):
        pair = cards[j:j + 2]
        sh = max(side_quest(n, i, t, l).h for _, n, i, t, l, _ in pair)
        for cid, n, i, t, l, _ in pair:
            docs[f"side-{cid}"] = side_quest(n, i, t, l, sh)
    c = data["contact"]
    docs["contact-linkedin"] = contact("linkedin", "LinkedIn", c["linkedin_label"], f"LinkedIn: {c['linkedin_label']}")
    docs["contact-email"] = contact("envelope", "Email", c["email"], f"Email: {c['email']}")
    return docs


def side_cards(data):
    cards = [(p["id"], p["name"], p["icon"], p["pitch"], f"{p['name']}: {p['pitch']}", p["url"])
             for p in data["projects"] if p["kind"] == "side"]
    cards.append(("now", "Now forging", "cog", data["now"] + ".", f"Now forging: {data['now']}.",
                  "https://github.com/UNKNOWN-X0/The-Long-Table"))
    return cards


def build(data):
    out, alts = {}, {}
    for theme, colours in THEMES.items():
        C.clear()
        C.update(colours)
        for name, doc in pages(data).items():
            out[f"assets/{theme}/{name}.svg"] = doc.svg()
            alts[name] = escape(doc.label, quote=True)

    def picture(name, width, narrow=None, reduced_motion=False):
        """GitHub picks the dark image under a dark colour scheme; the narrow header on phones."""
        dark = '(prefers-color-scheme: dark)'
        src = []
        if reduced_motion:
            static_name = name.removesuffix("-motion")
            static_narrow = narrow.removesuffix("-motion") if narrow else None
            if static_narrow:
                src += [f'<source media="(prefers-reduced-motion: reduce) and {dark} and (max-width: 600px)" srcset="assets/dark/{static_narrow}.svg">',
                        f'<source media="(prefers-reduced-motion: reduce) and (max-width: 600px)" srcset="assets/light/{static_narrow}.svg">']
            src += [f'<source media="(prefers-reduced-motion: reduce) and {dark}" srcset="assets/dark/{static_name}.svg">',
                    f'<source media="(prefers-reduced-motion: reduce)" srcset="assets/light/{static_name}.svg">']
        if narrow:
            src += [f'<source media="{dark} and (max-width: 600px)" srcset="assets/dark/{narrow}.svg">',
                    f'<source media="(max-width: 600px)" srcset="assets/light/{narrow}.svg">']
        src.append(f'<source media="{dark}" srcset="assets/dark/{name}.svg">')
        return (f'<picture>{"".join(src)}<img src="assets/light/{name}.svg" width="{width}" '
                f'alt="{alts[name]}"></picture>')

    def img(name, href=None, width=CARD, narrow=None):
        tag = picture(name, width, narrow)
        return f'<a href="{href}">{tag}</a>' if href else tag

    def row(*items):
        return ['<p align="center">', *items, "</p>"]

    main = [p for p in data["projects"] if p["kind"] == "main"]
    c = data["contact"]
    lines = ["<!-- Generated by tools/render.py from data/projects.json. Edit those, not this file. -->"]
    lines += row(picture("header-motion", WIDE, narrow="header-narrow-motion", reduced_motion=True))
    lines += row(img("attributes"), img("inventory"))
    lines += row(picture("section-main", WIDE, narrow="section-main-narrow"))
    lines += row(*[img(f"quest-{p['id']}", p["url"], narrow=f"quest-{p['id']}-solo") for p in main])
    lines += row(picture("section-side", WIDE, narrow="section-side-narrow"))
    lines += row(*[img(f"side-{cid}", url) for cid, *_, url in side_cards(data)])
    lines += row(picture("section-contact", WIDE, narrow="section-contact-narrow"))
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
    extra = []
    for folder, _, files in os.walk(os.path.join(ROOT, "assets")):
        for f in files:
            rel = os.path.relpath(os.path.join(folder, f), ROOT).replace(os.sep, "/")
            if rel not in outputs:
                extra.append(rel)
    extra.sort()
    if check and (stale or extra):
        print("out of date: " + ", ".join(stale + [f"{f} (unused)" for f in extra]) + " (run python3 tools/render.py)")
        return 1
    print(f"{len(stale)} file(s) written" if stale else "current: all outputs")
    return 0


if __name__ == "__main__":
    sys.exit(main("--check" in sys.argv[1:]))
