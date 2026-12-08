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

# Colour roles per theme (OKLCH-derived; text pairs pass WCAG AA on GitHub's page colours,
# #ffffff light and #0d1117 dark; deco and icon colours pass 3:1). The images have no
# ground of their own, so they sit on GitHub's page in either theme.
THEMES = {
    "light": dict(text="#111e3b", muted="#4d5b77", accent="#214bc9", action="#214bc9", icon="#214bc9",
                  deco="#b88000", feat="#8e6201", empty="#e3e9f5", line="#c1d1f3", mono="#214bc9"),
    "dark": dict(text="#e9ebee", muted="#adb1b7", accent="#ef656b", action="#ef656b", icon="#b9bec4",
                 deco="#d02a3a", feat="#b9bec4", empty="#2a2e33", line="#35383d", mono="#e9ebee"),
}
C = dict(THEMES["light"])  # the theme being rendered; build() switches it

PAD = 16             # inner margin of every image
CARD = 382           # two cards and GitHub's gap between images span WIDE
WIDE = 768


class Face:
    def __init__(self, file, key):
        font = TTFont(os.path.join(TOOLS, "fonts", file))
        self.key = key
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


class Doc:
    """One SVG: collects glyph and icon definitions so each is written once."""

    def __init__(self, w, h, label):
        self.w, self.h, self.label = w, h, label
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
        face = face or REGULAR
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
                f'<defs>{"".join(self.defs.values())}</defs>{"".join(self.body)}</svg>\n')


def level(data):
    return len(data["projects"])


def counts(data):
    return {k: sum(k in p["skills"] for p in data["projects"]) for k in data["skills"]}


# ---------------------------------------------------------------- windows

def emblem(doc, x, y, scale):
    """Streamline's quartered Protect Guard shield (tools/icons/emblem, 21x21 grid) with X and 0
    set diagonally in its two open quarters."""
    doc.icon("emblem/shield", x, y, scale, C["deco"])
    size = 6 * scale
    for ch, cx, cy in (("X", 13.5, 6.6), ("0", 7.5, 12.9)):
        doc.text(ch, x + cx * scale, y + cy * scale + size * 0.34, size, C["mono"], DISPLAY, anchor="middle")


def rule(doc, y, block=True):
    """Hairline across the image, with a pixel block at its left end on headings: the only frame there is."""
    doc.rect(0, y, doc.w, 2, C["line"])
    if block:
        doc.rect(0, y - 2, 6, 6, C["deco"])


def header(data, narrow):
    lv = level(data)
    label = (f"{data['name']} ({data['handle']}), {data['class']}, level {lv}. {data['tagline']} "
             f"Speaks {data['languages'].replace(' · ', ', ')}.")
    if not narrow:
        doc = Doc(WIDE, 0, label)
        emblem(doc, 0, PAD, 8)
        x = 168 + 32
        doc.text(data["name"], x, PAD + 50, 60, C["text"], DISPLAY)
        doc.text(data["handle"], x, PAD + 86, 19, C["accent"], SEMI)
        doc.text(f"  ·  {data['class']}  ·  Level {lv}", x + SEMI.width(data["handle"], 19), PAD + 86, 19, C["muted"])
        y = doc.para(data["tagline"], x, PAD + 120, 17, C["text"], WIDE - x, leading=1.5)
        doc.icon("translate", x, y - 2, 1, C["icon"])
        doc.text(data["languages"], x + 32, y + 15, 16, C["muted"])
        doc.h = max(y + 28, PAD + 168) + PAD
        return doc
    doc = Doc(CARD, 0, label)
    emblem(doc, 0, PAD, 4)
    x = 84 + 18
    first, last = data["name"].split(" ", 1)
    doc.text(first, x, PAD + 34, 38, C["text"], DISPLAY)
    doc.text(last, x, PAD + 68, 38, C["text"], DISPLAY)
    y = PAD + 116
    doc.text(data["handle"], 0, y, 17, C["accent"], SEMI)
    doc.text(f"  ·  {data['class']}  ·  Level {lv}", SEMI.width(data["handle"], 17), y, 17, C["muted"])
    y = doc.para(data["tagline"], 0, y + 30, 16, C["text"], CARD, leading=1.5)
    doc.icon("translate", 0, y - 2, 1, C["icon"])
    doc.text(data["languages"], 32, y + 15, 15, C["muted"])
    doc.h = y + 28 + PAD
    return doc


def heading(doc, title, y):
    rule(doc, y)
    doc.text(title, 0, y + 38, 30, C["accent"], DISPLAY)
    return y + 64


def attributes(data, h=None):
    c, total = counts(data), level(data)
    rows = sorted(data["skills"].items(), key=lambda kv: -c[kv[0]])
    label = "Attributes, counted from the public projects: " + "; ".join(
        f"{s['name']} {c[k]} of {total}" for k, s in rows) + "."
    doc = Doc(CARD, 0, label)
    y = heading(doc, "Attributes", PAD)
    name_w = max(REGULAR.width(s["name"], 15) for s in data["skills"].values())
    bx = 32 + name_w + 14
    gap = 2
    cell = int((CARD - 24 - bx + gap) / total) - gap
    for k, s in rows:
        doc.icon(s["icon"], 0, y - 2, 1, C["icon"])
        doc.text(s["name"], 32, y + 15, 15, C["text"])
        for i in range(total):
            doc.rect(bx + i * (cell + gap), y + 3, cell, 14, C["deco"] if i < c[k] else C["empty"])
        doc.text(str(c[k]), CARD, y + 16, 16, C["text"], SEMI, anchor="end")
        y += 32
    y = doc.para(f"Each bar counts the projects that use the skill, out of {total} public projects.",
                 0, y + 14, 13, C["muted"], CARD)
    doc.h = max(h or 0, y)
    return doc


def inventory(data, h=None):
    label = "Inventory: " + ", ".join(data["inventory"]) + "."
    doc = Doc(CARD, 0, label)
    y0 = heading(doc, "Inventory", PAD)
    sw, sh, gap = (CARD - 10) / 2, 36, 10
    for i, item in enumerate(data["inventory"]):
        x = (i % 2) * (sw + gap)
        y = y0 - 8 + (i // 2) * (sh + gap)
        doc.rect(x, y, sw, sh, C["line"])
        doc.rect(x + 2, y + 2, sw - 4, sh - 4, C["empty"])
        doc.text(item, x + sw / 2, y + 23, 15, C["text"], anchor="middle")
    rows = (len(data["inventory"]) + 1) // 2
    doc.h = max(h or 0, y0 - 8 + rows * (sh + gap))
    return doc


def section(title, icon, width=WIDE):
    doc = Doc(width, 76, title)
    rule(doc, 20)
    doc.icon(icon, 0, 38, 1, C["accent"])
    doc.text(title, 34, 60, 34, C["text"], DISPLAY)
    return doc


def card_head(doc, icon, name, y):
    """Rule, then the 48 px icon and the title beside it; returns the title's x."""
    rule(doc, y, block=False)
    doc.icon(icon, 0, y + 20, 2, C["icon"])
    return 48 + 16


def main_quest(p, h=None):
    label = f"{p['name']}: {p['pitch']} Feat: {p['fact']}. Built with {p['stack'].replace(' · ', ', ')}. {p['action']} it live."
    doc = Doc(CARD, 0, label)
    x = card_head(doc, p["icon"], p["name"], 8)
    y = doc.para(p["name"], x, 8 + 46, 28, C["text"], CARD - x, DISPLAY, 1.0)
    doc.icon("play", x - 3, y - 13, 1, C["action"])
    doc.text(f"{p['action']} live", x + 24, y + 4, 15, C["action"], SEMI)
    y = max(y + 22, 8 + 84) + 10
    y = doc.para(p["pitch"], 0, y, 15, C["text"], CARD, leading=1.5)
    doc.icon("trophy", 0, y - 8, 1, C["deco"])
    y = doc.para(p["fact"], 30, y + 8, 14, C["feat"], CARD - 30, leading=1.5)
    doc.text(p["stack"], 0, y + 6, 13, C["muted"])
    doc.h = max(h or 0, y + 6 + PAD + 8)
    return doc


def side_quest(name, icon, text, label, h=None):
    doc = Doc(CARD, 0, label)
    x = card_head(doc, icon, name, 8)
    size = 26
    while DISPLAY.width(name, size) > CARD - x - 28:
        size -= 0.5
    doc.text(name, x, 8 + 44, size, C["text"], DISPLAY)
    doc.icon("external-link", CARD - 22, 8 + 22, 1, C["action"])
    y = doc.para(text, x, 8 + 70, 14, C["muted"], CARD - x, leading=1.5)
    doc.h = max(h or 0, y + PAD - 6, 8 + 20 + 48 + PAD)
    return doc


def contact(icon, name, value, label):
    doc = Doc(CARD, 8 + 20 + 48 + PAD + 4, label)
    x = card_head(doc, icon, name, 8)
    doc.text(name, x, 8 + 44, 26, C["text"], DISPLAY)
    doc.icon("external-link", CARD - 22, 8 + 22, 1, C["action"])
    doc.text(value, x, 8 + 68, 14, C["muted"])
    return doc


# ---------------------------------------------------------------- page

def pages(data):
    """Every image for the current theme, keyed by name."""
    docs = {"header": header(data, False), "header-narrow": header(data, True)}
    h = max(attributes(data).h, inventory(data).h)
    docs["attributes"], docs["inventory"] = attributes(data, h), inventory(data, h)
    for key, title, icon in (("main", "Main quests", "flag"), ("side", "Side quests", "location-pin"),
                             ("contact", "Contact", "envelope")):
        docs[f"section-{key}"] = section(title, icon)
        docs[f"section-{key}-narrow"] = section(title, icon, CARD)  # phones: full-size type
    main = [p for p in data["projects"] if p["kind"] == "main"]
    for i in range(0, len(main), 2):
        pair = main[i:i + 2]
        mh = max(main_quest(p).h for p in pair)
        for p in pair:
            docs[f"quest-{p['id']}"] = main_quest(p, mh)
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

    def picture(name, width, narrow=None):
        """GitHub picks the dark image under a dark colour scheme; the narrow header on phones."""
        dark = '(prefers-color-scheme: dark)'
        src = []
        if narrow:
            src += [f'<source media="{dark} and (max-width: 600px)" srcset="assets/dark/{narrow}.svg">',
                    f'<source media="(max-width: 600px)" srcset="assets/light/{narrow}.svg">']
        src.append(f'<source media="{dark}" srcset="assets/dark/{name}.svg">')
        return (f'<picture>{"".join(src)}<img src="assets/light/{name}.svg" width="{width}" '
                f'alt="{alts[name]}"></picture>')

    def img(name, href=None, width=CARD):
        tag = picture(name, width)
        return f'<a href="{href}">{tag}</a>' if href else tag

    def row(*items):
        return ['<p align="center">', *items, "</p>"]

    main = [p for p in data["projects"] if p["kind"] == "main"]
    c = data["contact"]
    lines = ["<!-- Generated by tools/render.py from data/projects.json. Edit those, not this file. -->"]
    lines += row(picture("header", WIDE, narrow="header-narrow"))
    lines += row(img("attributes"), img("inventory"))
    lines += row(picture("section-main", WIDE, narrow="section-main-narrow"))
    lines += row(*[img(f"quest-{p['id']}", p["url"]) for p in main])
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
