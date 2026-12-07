#!/usr/bin/env python3
"""Render the profile's character sheet from data/projects.json.

    python3 tools/render.py          write assets/*.svg and README.md
    python3 tools/render.py --check  exit 1 if any output is out of date

No dependencies. Every number shown is derived from the data file: the level is the
count of public projects, and each attribute bar counts the projects that use it.
"""
import json
import os
import sys
from html import escape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

THEMES = {
    "light": {"paper": "#f6efdf", "panel": "#efe4cc", "ink": "#2a211a", "muted": "#5f5040",
              "line": "#b9a37e", "accent": "#b4400f", "empty": "#ddd0b4", "field": "#b4400f", "mark": "#f6efdf", "rim": "#e08a4f"},
    "dark": {"paper": "#161a22", "panel": "#1d222c", "ink": "#ece4d2", "muted": "#b3a993",
             "line": "#3d4452", "accent": "#f39c3d", "empty": "#2c323e", "field": "#f39c3d", "mark": "#161a22", "rim": "#b86a1f"},
}
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace"

# 5x7 pixel font.
FONT = {
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "B": ["11110", "10001", "10001", "11110", "10001", "10001", "11110"],
    "C": ["01111", "10000", "10000", "10000", "10000", "10000", "01111"],
    "D": ["11110", "10001", "10001", "10001", "10001", "10001", "11110"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "F": ["11111", "10000", "10000", "11110", "10000", "10000", "10000"],
    "G": ["01111", "10000", "10000", "10011", "10001", "10001", "01111"],
    "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    "I": ["11111", "00100", "00100", "00100", "00100", "00100", "11111"],
    "J": ["00111", "00010", "00010", "00010", "00010", "10010", "01100"],
    "K": ["10001", "10010", "10100", "11000", "10100", "10010", "10001"],
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
    "Q": ["01110", "10001", "10001", "10001", "10101", "10010", "01101"],
    "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    "S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    "U": ["10001", "10001", "10001", "10001", "10001", "10001", "01110"],
    "V": ["10001", "10001", "10001", "10001", "10001", "01010", "00100"],
    "W": ["10001", "10001", "10001", "10101", "10101", "10101", "01010"],
    "X": ["10001", "10001", "01010", "00100", "01010", "10001", "10001"],
    "Y": ["10001", "10001", "01010", "00100", "00100", "00100", "00100"],
    "Z": ["11111", "00001", "00010", "00100", "01000", "10000", "11111"],
    "0": ["01110", "10011", "10101", "10101", "11001", "10001", "01110"],
    "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
    "2": ["01110", "10001", "00001", "00010", "00100", "01000", "11111"],
    "3": ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
    "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
    "5": ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
    "6": ["01110", "10000", "10000", "11110", "10001", "10001", "01110"],
    "7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
    "8": ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
    "9": ["01110", "10001", "10001", "01111", "00001", "00001", "01110"],
    "-": ["00000", "00000", "00000", "11111", "00000", "00000", "00000"],
    ".": ["00000", "00000", "00000", "00000", "00000", "01100", "01100"],
    " ": ["00000"] * 7,
}


def pixel_text(text, x, y, scale, color):
    """Rects for text in the pixel font; returns (svg, width)."""
    rects, cx = [], x
    for ch in text.upper():
        glyph = FONT.get(ch, FONT[" "])
        for r, row in enumerate(glyph):
            c = 0
            while c < 5:
                if row[c] == "1":
                    run = c
                    while run < 5 and row[run] == "1":
                        run += 1
                    rects.append(f'<rect x="{cx + c * scale}" y="{y + r * scale}" width="{(run - c) * scale}" height="{scale}"/>')
                    c = run
                else:
                    c += 1
        cx += 6 * scale
    return f'<g fill="{color}">{"".join(rects)}</g>', cx - x - scale


def grid(rows, x, y, scale, colors):
    """Rects for a character-grid sprite; '.' is transparent."""
    out = []
    for r, row in enumerate(rows):
        for c, ch in enumerate(row):
            if ch != ".":
                out.append(f'<rect x="{x + c * scale}" y="{y + r * scale}" width="{scale}" height="{scale}" fill="{colors[ch]}"/>')
    return "".join(out)


def emblem_rows():
    """A heraldic shield with the X0 monogram and a chevron band."""
    w, h = 17, 20
    half = [8] * 12 + [8, 7, 7, 6, 5, 4, 2, 1]
    inside = [[abs(c - 8) < half[r] for c in range(w)] for r in range(h)]
    rows = []
    for r in range(h):
        row = ""
        for c in range(w):
            if not inside[r][c]:
                row += "."
                continue
            edge = r == 0 or not all(0 <= r + dr < h and 0 <= c + dc < w and inside[r + dr][c + dc]
                                     for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)))
            row += "o" if edge else "f"
        rows.append(list(row))
    for r in range(h):                            # inner rim, one cell inside the outline
        for c in range(w):
            if rows[r][c] == "f" and any(0 <= r + dr < h and 0 <= c + dc < w and rows[r + dr][c + dc] == "o"
                                         for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                rows[r][c] = "r"
    for gx, ch in ((3, "X"), (9, "0")):          # monogram
        for r, line in enumerate(FONT[ch]):
            for c, bit in enumerate(line):
                if bit == "1":
                    rows[5 + r][gx + c] = "m"
    return ["".join(r) for r in rows]


ICONS = {  # 16x16 sprites; o outline, other letters per palette
    "long-table": ["................", "......y.........", "......y...y.....", ".....oyo..y.....", ".....owo.oyo....",
                   "....oooooowoooo.", "..obbbbbbbbbbbbo", "..oBBBBBBBBBBBBo", "..oooooooooooooo", "...ob.......bo..",
                   "...ob.......bo..", "...ob.......bo..", "...oo.......oo..", "................", "................", "................"],
    "autonomy": ["................", "..oooooo.oooooo.", ".owwwwwwowwwwwwo", ".owkkkwwowkkkkwo", ".owwwwwwowwwyywo", ".owkkkkwowwwywwo",
                 ".owwwwwwowwyyywo", ".owkkkwwowwwywwo", ".owwwwwwowwywwwo", ".owkkkkwowwwwwwo", ".owwwwwwowkkkwwo", ".oooooooooooooo.",
                 "..obbbbbbbbbbbo.", "...oooooooooooo.", "................", "................"],
    "blackjack": ["................", "...oooooooo.....", "..owwwwwwwwo....", "..owkwwwwwwo....", "..owwwwkwwwo....", "..owwwkkkwwoooo.",
                  "..owwkkkkkwwwwo.", "..owwkkkkkwwrwo.", "..owwwwkwwwrrro.", "..owwwkkkwwwrwo.", "..owwwwwwwwwwwo.", "..owwwwwwwwwkwo.",
                  "..oooooooowwwwo.", "..........ooooo.", "................", "................"],
    "oops": ["................", "................", "..oooooooooooo..", ".owwwwwwwwwwwwo.", ".owwkkwwwwrrwwo.", ".owkwwkwwrwwrwo.",
             ".owkwwkwwwwwrwo.", ".owkwwkwwwwrwwo.", ".owwkkwwwwrwwwo.", ".owwwwwwwwwwwwo.", ".owwwwwwwwrwwwo.", ".oggggggggggggo.",
             ".oGGGGGGGGGGGGo.", "..oooooooooooo..", "................", "................"],
    "deutsch": ["................", ".oooooooooooooo.", ".okkkkkkkkkkkko.", ".okkkkkkkkkkkko.", ".okkkkkkkkkkkko.", ".orrrrrrrrrrrro.",
                ".orrrrrrrrrrrro.", ".orrrrrrrrrrrro.", ".oyyyyyyyyyyyyo.", ".oyyyyyyyyyyyyo.", ".oyyyyyyyyyyyyo.", ".oooooooooooooo.",
                "...ooo..........", "...oo...........", "...o............", "................"],
    "world": ["................", ".....oooooo.....", "...oobbbbbboo...", "..obbgggbbbbbo..", "..obgggggbbbbo..", ".obbggggbbbggbo.",
              ".obbbgggbbgggbo.", ".obbbbgbbbggggo.", ".obbbbbbbbgggbo.", ".obbggbbbbbggbo.", "..obgggbbbbbbo..", "..obbggbbbbbbo..",
              "...oobbbbbboo...", ".....oooooo.....", "................", "................"],
    "rpg": ["................", ".............oo.", "............owo.", "...........owwo.", "..........owwo..", ".........owwo...",
            "........owwo....", ".......owwo.....", "..oo..owwo......", "..oyooowo.......", "...oyyoo........", "...oyyo.........",
            "..oyoooyo.......", ".oyo...oo.......", ".oo.............", "................"],
    "waste": ["................", "................", "..oooooooooooo..", "..oGGGGGGGGGGo..", "...oooooooooo...", "...ogobobyoro....",
              "...ogobobyoro...", "...ogobobyoro...", "...ogobobyoro...", "...ogobobyoro...", "...ogobobyoro...", "...ogobobyoro...",
              "...oooooooooo...", "................", "................", "................"],
    "clicker": ["................", ".y......y.......", "..y....y........", "...........y....", ".....o......y...", ".....oo.........",
                ".....owo........", ".....owwo.......", ".....owwwo......", ".....owwwwo.....", ".....owwwwwo....", ".....owwoooo....",
                ".....owo.owo....", ".....oo..owo....", ".........oo.....", "................"],
}
ICON_COLORS = {"o": "#3a2c22", "w": "#fbf7ee", "k": "#2a211a", "b": "#b07a43", "B": "#8a5a2b", "y": "#f2b63a",
               "r": "#c8372d", "g": "#3f9b5a", "G": "#2f7a46"}
ICON_COLORS_BY_ID = {"world": {"b": "#3d7cc9", "g": "#4f9d5d"}, "waste": {"b": "#3d7cc9"}}


def fix(rows):
    return [r[:16].ljust(16, ".") for r in rows]


def icon_svg(pid):
    colors = dict(ICON_COLORS, **ICON_COLORS_BY_ID.get(pid, {}))
    body = grid(fix(ICONS[pid]), 0, 0, 1, colors)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" width="32" height="32" '
            f'shape-rendering="crispEdges">{body}</svg>\n')


def frame(w, h, t):
    """Paper panel with stepped pixel corners."""
    s = 6
    pts = f"{s},0 {w - s},0 {w - s},{s} {w},{s} {w},{h - s} {w - s},{h - s} {w - s},{h} {s},{h} {s},{h - s} 0,{h - s} 0,{s} {s},{s}"
    inner = 6
    ipts = (f"{s + inner},{inner} {w - s - inner},{inner} {w - s - inner},{s + inner} {w - inner},{s + inner} "
            f"{w - inner},{h - s - inner} {w - s - inner},{h - s - inner} {w - s - inner},{h - inner} {s + inner},{h - inner} "
            f"{s + inner},{h - s - inner} {inner},{h - s - inner} {inner},{s + inner} {s + inner},{s + inner}")
    return (f'<polygon points="{pts}" fill="{t["line"]}"/>'
            f'<polygon points="{ipts}" fill="{t["paper"]}"/>')


def header_svg(data, t):
    w, h = 880, 230
    level = len(data["projects"])
    em = emblem_rows()
    scale = 9
    em_svg = grid(em, 48, (h - len(em) * scale) // 2, scale,
                  {"o": t["ink"], "f": t["field"], "m": t["mark"], "r": t["rim"]})
    x = 48 + 17 * scale + 44
    title, _ = pixel_text(data["name"], x, 52, 8, t["ink"])
    cls, cw = pixel_text(data["class"], x, 128, 4, t["accent"])
    lv, _ = pixel_text(f"LV {level}", x, 172, 4, t["muted"])
    label = f'{escape(data["name"])}, {escape(data["class"])}, level {level}: the number of public projects'
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" role="img" '
            f'aria-label="{label}" shape-rendering="crispEdges"><title>{label}</title>'
            f'{frame(w, h, t)}{em_svg}{title}{cls}{lv}</svg>\n')


def sheet_svg(data, t):
    w = 560
    counts = {k: sum(k in p["skills"] for p in data["projects"]) for k in data["skills"]}
    top = max(counts.values())
    rows = sorted(data["skills"].items(), key=lambda kv: -counts[kv[0]])
    y = 44
    out = []
    label, _ = pixel_text("ATTRIBUTES", 36, y, 3, t["accent"])
    out.append(label)
    y += 46
    cell, gap = 22, 5
    for key, name in rows:
        out.append(f'<text x="36" y="{y + 18}" font-family="{MONO}" font-size="22" fill="{t["ink"]}">{escape(name)}</text>')
        bx = w - 36 - 34 - top * (cell + gap)
        for i in range(top):
            fill = t["accent"] if i < counts[key] else t["empty"]
            out.append(f'<rect x="{bx + i * (cell + gap)}" y="{y}" width="{cell}" height="{cell}" fill="{fill}"/>')
        n = counts[key]
        out.append(f'<text x="{w - 36}" y="{y + 18}" text-anchor="end" font-family="{MONO}" font-size="22" '
                   f'fill="{t["muted"]}">{n}</text>')
        y += 40
    y += 22
    label, _ = pixel_text("INVENTORY", 36, y, 3, t["accent"])
    out.append(label)
    y += 42
    x, slot_h = 36, 40
    for item in data["inventory"]:
        sw = 28 + 13.3 * len(item)
        if x + sw > w - 36:
            x, y = 36, y + slot_h + 12
        out.append(f'<rect x="{x}" y="{y}" width="{sw}" height="{slot_h}" fill="{t["panel"]}" stroke="{t["line"]}" stroke-width="3"/>'
                   f'<text x="{x + sw / 2}" y="{y + 27}" text-anchor="middle" font-family="{MONO}" font-size="22" '
                   f'fill="{t["ink"]}">{escape(item)}</text>')
        x += sw + 12
    h = y + slot_h + 36
    desc = "Attributes: " + "; ".join(f"{name}, {counts[k]} of {len(data['projects'])} projects" for k, name in rows)
    desc += ". Inventory: " + ", ".join(data["inventory"]) + "."
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" role="img" '
            f'aria-label="{escape(desc)}" shape-rendering="crispEdges"><title>{escape(desc)}</title>'
            f'{frame(w, h, t)}{"".join(out)}</svg>\n')


def picture(name, alt, width):
    return (f'<picture>\n  <source media="(prefers-color-scheme: dark)" srcset="assets/{name}-dark.svg">\n'
            f'  <img src="assets/{name}-light.svg" width="{width}" alt="{escape(alt)}">\n</picture>')


def readme(data):
    level = len(data["projects"])
    counts = {k: sum(k in p["skills"] for p in data["projects"]) for k in data["skills"]}
    rows = sorted(data["skills"].items(), key=lambda kv: -counts[kv[0]])
    sheet_alt = ("Attributes: " + ", ".join(f"{n} {counts[k]}" for k, n in rows)
                 + ". Inventory: " + ", ".join(data["inventory"]) + ".")

    def gh(p):
        return f"https://github.com/UNKNOWN-X0/{p['repo']}"

    main = [p for p in data["projects"] if p["kind"] == "main"]
    side = [p for p in data["projects"] if p["kind"] == "side"]
    lines = [
        "<!-- Generated by tools/render.py from data/projects.json. Edit those, not this file. -->",
        '<p align="center">',
        picture("header", f"{data['name']}, {data['class']}, level {level}", 880).replace("\n", "\n  "),
        "</p>",
        "",
        f'<p align="center">{escape(data["tagline"])}<br>Most of them run as plain web pages with nothing to install.</p>',
        "",
        '<p align="center">🗣️ English · ไทย · Deutsch</p>',
        "",
        "## 📜 Character sheet",
        "",
        '<p align="center">',
        picture("sheet", sheet_alt, 560).replace("\n", "\n  "),
        "</p>",
        "",
        f"<sub>Each bar counts the public projects that use that skill. Level {level} is the number of public projects.</sub>",
        "",
        "## ⚔️ Main quests",
        "",
    ]
    for p in main:
        lines += [
            f'### <img src="assets/icons/{p["id"]}.svg" width="28" height="28" alt=""> [{p["name"]}]({gh(p)})',
            "",
            f'{escape(p["pitch"])}<br>🏆 {escape(p["fact"])}<br>'
            f'<code>{escape(p["stack"])}</code> · <a href="{p["url"]}"><b>▶ {p["action"]}</b></a>',
            "",
        ]
    lines += ["## 🧭 Side quests", ""]
    for p in side:
        lines.append(f'- <img src="assets/icons/{p["id"]}.svg" width="20" height="20" alt=""> '
                     f'**[{p["name"]}]({p["url"]})**: {escape(p["pitch"])}')
    lines += ["", f"🔨 **Now forging:** {escape(data['now'])}.", ""]
    return "\n".join(lines)


def outputs():
    with open(os.path.join(ROOT, "data", "projects.json"), encoding="utf-8") as f:
        data = json.load(f)
    out = {}
    for name, t in THEMES.items():
        out[f"assets/header-{name}.svg"] = header_svg(data, t)
        out[f"assets/sheet-{name}.svg"] = sheet_svg(data, t)
    for p in data["projects"]:
        out[f"assets/icons/{p['id']}.svg"] = icon_svg(p["id"])
    out["README.md"] = readme(data)
    return out


def main(check):
    stale = []
    for rel, text in outputs().items():
        path = os.path.join(ROOT, rel)
        have = open(path, encoding="utf-8").read() if os.path.exists(path) else None
        if have != text:
            stale.append(rel)
            if not check:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)
    if check and stale:
        print("out of date: " + ", ".join(stale) + " (run python3 tools/render.py)")
        return 1
    print(("wrote " if stale else "current: ") + (", ".join(stale) if stale else "all outputs"))
    return 0


if __name__ == "__main__":
    sys.exit(main("--check" in sys.argv[1:]))
