#!/usr/bin/env python3
"""Convert a deck-architect Marp deck to an editable PowerPoint file.

Native text boxes, tables, shapes and pictures (not screenshots), speaker notes,
optional corporate template (.potx/.pptx). Text is measured with the real theme
font (Pillow) when it can be found; each slide gets the largest body size from
20 pt down that fits. Mermaid flowcharts, ASCII arrow chains and timelines in
code blocks become native shapes or tables; tables reuse the template's own
sample-table cell styling. Supports the Markdown subset in references/slides.md.

Usage:
  md2pptx.py DECK.md -o DECK.pptx [--template T.potx] [--report R.json]
             [--layout-content NAME] [--layout-title NAME] [--layout-divider NAME]
  md2pptx.py --list-layouts T.potx

Needs python-pptx; pillow for real font metrics
(e.g. `uv run --with python-pptx --with pillow python md2pptx.py ...`).
"""
from __future__ import annotations

import argparse
import copy
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_THEME_COLOR
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE, PP_PLACEHOLDER
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.parts.image import Image as PptxImage
from pptx.util import Emu, Inches, Pt

sys.path.insert(0, str(Path(__file__).resolve().parent))
from native_blocks import code_block_native, rank_nodes  # noqa: E402

NAVY = RGBColor(0x1F, 0x38, 0x64)
GRAY = RGBColor(0x59, 0x59, 0x59)
CODE_BG = RGBColor(0xF3, 0xF4, 0xF6)
GAP = 0.15
FILL = 0.985          # share of the content area the estimate may use; estimates match PowerPoint within ~1%
BODY_MAX, BODY_MIN, BODY_STEP = 20.0, 8.0, 0.5
CAP = {"para": 20, "table": 18, "code": 16, "diagram": 16}   # largest size per block type
SIZE_CAP = {"": 20, "small": 17, "tiny": 15}                 # largest size per Marp size class
CHAR_W = 0.45        # average glyph width in em when no font file is found; set from the theme font
FONT_W = {"calibri": 0.45, "carlito": 0.45, "aptos": 0.49, "segoe ui": 0.5, "arial": 0.5, "liberation sans": 0.5,
          "helvetica": 0.5, "open sans": 0.53, "verdana": 0.58, "dejavu sans": 0.55, "noto sans": 0.52}
DARK_TEXT = RGBColor(0x1F, 0x1F, 0x1F)
LIGHT_TEXT = RGBColor(0xFF, 0xFF, 0xFF)
CODE_CHAR_W = 0.62   # monospace fallback; LibreOffice substitutes a wider font for Consolas
IMG_MAX_H = 5.75     # inches at a 20 pt body
CELL_MX, CELL_MY = 0.10, 0.03
MONO = "Consolas"
WIN_FONT_FILES = {   # family -> (regular, bold) file names in Windows font folders
    "segoe ui": ("segoeui.ttf", "segoeuib.ttf"), "segoe ui semibold": ("seguisb.ttf", "segoeuib.ttf"),
    "segoe ui light": ("segoeuil.ttf", "segoeuib.ttf"), "calibri": ("calibri.ttf", "calibrib.ttf"),
    "calibri light": ("calibril.ttf", "calibrib.ttf"), "arial": ("arial.ttf", "arialbd.ttf"),
    "aptos": ("aptos.ttf", "aptos-bold.ttf"), "aptos display": ("aptos-display.ttf", "aptos-display-bold.ttf"),
    "consolas": ("consola.ttf", "consolab.ttf"), "verdana": ("verdana.ttf", "verdanab.ttf"),
    "tahoma": ("tahoma.ttf", "tahomabd.ttf"), "courier new": ("cour.ttf", "courbd.ttf"),
    "cascadia mono": ("CascadiaMono.ttf", "CascadiaMono.ttf"), "georgia": ("georgia.ttf", "georgiab.ttf"),
}

DIRECTIVE_LINE = re.compile(r"^\s*_?(class|paginate|header|footer|backgroundColor|color|theme|size)\s*:", re.I)
LIST_RE = re.compile(r"^(\s*)(- |\* |\d+\. )(.*)$")
IMG_RE = re.compile(r"^!\[([^\]]*)\]\(([^)\s]+)\)$")


# ---------- parsing ----------

def split_slides(md: str) -> list[str]:
    md = re.sub(r"\A---\n.*?\n---\n", "", md, flags=re.S)
    slides, cur, fence = [], [], False
    for line in md.split("\n"):
        if line.lstrip().startswith("```"):
            fence = not fence
        if not fence and line.strip() == "---":
            slides.append("\n".join(cur))
            cur = []
        else:
            cur.append(line)
    slides.append("\n".join(cur))
    return slides


def parse_slide(txt: str, base: Path) -> dict:
    notes, classes, paginate = [], set(), True

    def grab(m):
        nonlocal paginate
        c = m.group(1).strip()
        lines = [l for l in c.splitlines() if l.strip()]
        if lines and all(DIRECTIVE_LINE.match(l) for l in lines):
            for l in lines:
                k, _, v = l.strip().partition(":")
                k = k.strip().lstrip("_")
                if k == "class":
                    classes.update(v.split())
                elif k == "paginate" and v.strip() == "false":
                    paginate = False
        else:
            notes.append(c)
        return ""

    txt = re.sub(r"<!--(.*?)-->", grab, txt, flags=re.S)
    title, body = None, []
    for line in txt.strip("\n").split("\n"):
        if title is None and line.startswith("# "):
            title = line[2:].strip()
        else:
            body.append(line)
    return {"title": title or "", "blocks": parse_blocks(body, "", base), "notes": "\n\n".join(notes),
            "classes": classes, "paginate": paginate}


def find_close(lines, i):
    depth, j = 1, i + 1
    while j < len(lines):
        t = lines[j].strip()
        if t.startswith("<div"):
            depth += 1
        elif t == "</div>":
            depth -= 1
            if depth == 0:
                return j
        j += 1
    raise ValueError("unclosed <div>")


def size_of(classes, inherited):
    return "tiny" if "tiny" in classes else "small" if "small" in classes else inherited


def parse_blocks(lines, size, base: Path):
    blocks, i = [], 0
    while i < len(lines):
        s = lines[i].strip()
        if not s:
            i += 1
            continue
        m = re.match(r'<div(?: class="([^"]*)")?>$', s)
        if m:
            j = find_close(lines, i)
            classes = (m.group(1) or "").split()
            sz = size_of(classes, size)
            inner = lines[i + 1:j]
            if "cols" in classes:
                cols, k = [], 0
                while k < len(inner):
                    if inner[k].strip().startswith("<div"):
                        e = find_close(inner, k)
                        cm = re.match(r'<div(?: class="([^"]*)")?>', inner[k].strip())
                        cols.append(parse_blocks(inner[k + 1:e], size_of((cm.group(1) or "").split(), sz), base))
                        k = e + 1
                    else:
                        k += 1
                blocks.append({"t": "cols", "cols": cols})
            else:
                blocks.extend(parse_blocks(inner, sz, base))
            i = j + 1
            continue
        m = re.match(r'<p class="note">(.*)</p>$', s)
        if m:
            blocks.append({"t": "para", "items": [(0, None, m.group(1))], "size": size, "note": True})
            i += 1
            continue
        m = IMG_RE.match(s)
        if m:
            path = (base / m.group(2)).resolve()
            if path.exists():
                px_w, px_h = PptxImage.from_file(str(path)).size
                blocks.append({"t": "img", "path": str(path), "ar": px_h / max(px_w, 1), "size": size})
            else:
                blocks.append({"t": "para", "items": [(0, None, f"[missing image: {m.group(2)}]")], "size": size})
                print(f"warning: image not found: {path}", file=sys.stderr)
            i += 1
            continue
        if s.startswith("```"):
            lang = s.strip("`").strip()
            j = i + 1
            while j < len(lines) and not lines[j].strip().startswith("```"):
                j += 1
            code = lines[i + 1:j] or [""]
            native = code_block_native(lang, code)
            if native:
                native["size"] = size
                blocks.append(native)
                i = j + 1
                continue
            if lang == "mermaid":
                print("warning: mermaid block shown as code; run build_deck.py to render diagrams", file=sys.stderr)
            blocks.append({"t": "code", "lines": code, "size": size})
            i = j + 1
            continue
        if s.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                row = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{3,}:?", c) for c in row):
                    rows.append(row)
                i += 1
            blocks.append({"t": "table", "rows": rows, "size": size})
            continue
        if LIST_RE.match(lines[i]):
            items = []
            while i < len(lines) and lines[i].strip():
                lm = LIST_RE.match(lines[i])
                if lm:
                    level = len(lm.group(1)) // 2
                    num = lm.group(2).strip() if lm.group(2)[0].isdigit() else None
                    items.append([level, num, lm.group(3).strip()])
                elif items:
                    items[-1][2] += " " + lines[i].strip()
                i += 1
            blocks.append({"t": "para", "items": [tuple(x) for x in items], "size": size, "list": True})
            continue
        para = []
        while i < len(lines) and lines[i].strip() and not LIST_RE.match(lines[i]) \
                and not lines[i].strip().startswith(("|", "```", "<", "![")):
            para.append(lines[i].strip())
            i += 1
        if not para:
            print(f"warning: ignored line: {s[:60]}", file=sys.stderr)
            i += 1
            continue
        text = " ".join(para)
        heading = re.fullmatch(r"\*\*(.+)\*\*", text) is not None
        blocks.append({"t": "para", "items": [(0, None, text)], "size": size, "heading": heading})
    return blocks


# ---------- measuring ----------

def plain(t):
    return re.sub(r"\*\*|`", "", t)


def font_dirs():
    if os.name == "nt":
        return [d for d in (Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts",
                            Path(os.environ.get("LOCALAPPDATA", ".")) / "Microsoft" / "Windows" / "Fonts") if d.is_dir()]
    return [d for d in (Path("/mnt/c/Windows/Fonts"),) if d.is_dir()]


def find_font_file(family: str, bold=False) -> str | None:
    fam = family.lower()
    for d in font_dirs():
        f = d / WIN_FONT_FILES.get(fam, ("", ""))[bold]
        if fam in WIN_FONT_FILES and f.exists():
            return str(f)
    if shutil.which("fc-match"):
        p = subprocess.run(["fc-match", "-f", "%{family}\t%{file}", family + (":bold" if bold else "")],
                           capture_output=True, text=True)
        fams, _, path = p.stdout.partition("\t")
        if fam in [x.strip().lower() for x in fams.split(",")] and path:
            return path
    return None


class Metrics:
    """Text widths from the real font files (max over the given families); falls back to an average glyph
    width when Pillow or the fonts are missing. PowerPoint's single line spacing is 1.2 x the size for every
    font; LibreOffice uses the font's own line height (font_lines=True)."""

    def __init__(self, families, mono=MONO, font_lines=False):
        self.families, self.cache, self.files = list(families), {}, {}
        try:
            from PIL import ImageFont
        except ImportError:
            ImageFont = None
        fonts = {"r": [], "b": [], "m": []}
        for style, fams, bold in (("r", self.families, False), ("b", self.families, True), ("m", [mono], False)):
            for fam in fams:
                f = find_font_file(fam, bold) if ImageFont else None
                if f:
                    fonts[style].append(ImageFont.truetype(f, 1000))
                    self.files.setdefault(style, f)
        self.fonts = fonts
        self.line = {s: max([f.font.height / 1000 for f in fs if font_lines] + [1.2]) for s, fs in fonts.items()}
        self.line["b"] = max(self.line["b"], self.line["r"])

    @property
    def real(self):
        return bool(self.fonts["r"])

    def em(self, text, style="r"):
        k = (text, style)
        if k not in self.cache:
            fs = self.fonts[style] or (self.fonts["r"] if style == "b" else [])
            if fs:
                w = max(f.getlength(text) for f in fs) / 1000 * (1.06 if style == "b" and not self.fonts["b"] else 1)
            else:
                w = len(text) * (CODE_CHAR_W if style == "m" else CHAR_W * (1.08 if style == "b" else 1))
            self.cache[k] = w * 1.02
        return self.cache[k]


METRICS = Metrics([])          # replaced in build()
TITLE_METRICS = METRICS


def units(text, bold=False):
    """Unbreakable words as lists of (text, style) segments; style r/b/m from **bold** and `code`."""
    out, glue = [], False
    for k, chunk in enumerate(re.split(r"\*\*", text)):
        for m, piece in enumerate(re.split(r"`", chunk)):
            style = "m" if m % 2 else "b" if (k % 2 or bold) else "r"
            for part in re.split(r"(\s+)", piece):
                if not part:
                    continue
                if part.isspace():
                    glue = False
                elif glue and out:
                    out[-1].append((part, style))
                else:
                    out.append([(part, style)])
                    glue = True
    return out


def unit_w(u, pt, metrics=None):
    metrics = metrics or METRICS
    return sum(metrics.em(t, s) for t, s in u) * pt / 72


_LINES: dict = {}


def n_lines(text, width_in, pt, bold=False, metrics=None):
    metrics = metrics or METRICS
    key = (text, round(width_in, 3), pt, bold, id(metrics))
    if key in _LINES:
        return _LINES[key]
    width_in = max(width_in, 0.05)
    sp = metrics.em(" ") * pt / 72
    total = 0
    for part in text.split("<br>"):
        lines, cur = 1, 0.0
        for u in units(part, bold):
            w = unit_w(u, pt, metrics)
            if w > width_in:                      # PowerPoint breaks the word mid-way
                if cur:
                    lines += 1
                extra = int(w // width_in)
                lines, cur = lines + extra, w - extra * width_in
            elif cur and cur + sp + w > width_in:
                lines, cur = lines + 1, w
            else:
                cur += (sp if cur else 0) + w
        total += lines
    _LINES[key] = total
    return total


def longest_word(text, pt, bold=False):
    return max((unit_w(u, pt) for part in text.split("<br>") for u in units(part, bold)), default=0.0)


def line_in(pt, style="r"):
    return pt * METRICS.line[style] / 72


def block_pt(b, body):
    pt = min(body, CAP[b["t"]], SIZE_CAP[b.get("size", "")])
    return min(pt, max(12.0, pt * 0.85)) if b.get("note") else pt


def indent_in(level, listy):
    return (0.32 + 0.35 * level) if listy else 0.0


def code_pt(b, w, body):
    longest = max((METRICS.em(l, "m") for l in b["lines"]), default=0) or 1
    fit = (w - 0.32) * 72 / longest
    return max(1.0, math.floor(min(block_pt(b, body), fit) * 2) / 2)


def table_pt(b, body):
    return block_pt(b, body)


def label_col(rows):
    return bool(rows) and not rows[0][0].strip()


def cell(r, j):
    return r[j] if j < len(r) else ""


def cell_bold(rows, i, j):
    return i == 0 or (j == 0 and label_col(rows))


def row_heights(rows, widths, pt):
    hs = []
    for i, r in enumerate(rows):
        lines = max(n_lines(cell(r, j), widths[j] - 2 * CELL_MX, pt, cell_bold(rows, i, j)) for j in range(len(widths)))
        hs.append(lines * line_in(pt, "b" if i == 0 else "r") + 2 * CELL_MY + 0.03)
    return hs


_COLS: dict = {}


def col_widths(rows, w, pt):
    """Floors keep the longest word whole (identifiers never break); the rest is shared by a damped
    length weight, then nudged column-to-column while that lowers the table height."""
    key = (id(rows), round(w, 3), pt)
    if key in _COLS:
        return _COLS[key]
    n = max(len(r) for r in rows)
    floor, weight = [], []
    for j in range(n):
        numeric = all(re.fullmatch(r"[\d.,%x×+\-–#~≈<>/ ]*", plain(cell(r, j))) for r in rows[1:])
        word = max(longest_word(cell(r, j), pt, cell_bold(rows, i, j)) for i, r in enumerate(rows))
        floor.append(max(word + 2 * CELL_MX + 0.04, 0.5 if numeric else 0.85))
        lens = sorted(len(plain(cell(r, j))) for r in rows)
        typical = lens[max(0, math.ceil(len(lens) * 0.8) - 1)]
        weight.append(max(2.2, typical ** 0.58))
    if sum(floor) >= w:
        ws = [w * f / sum(floor) for f in floor]
    else:
        spare = w - sum(floor)
        ws = [f + spare * x / sum(weight) for f, x in zip(floor, weight)]
        # no column wider than its longest unwrapped line; the excess goes to columns that still wrap
        nat = [max(f, max(longest_line_w(cell(r, j), pt) * (1.06 if cell_bold(rows, i, j) else 1)
                          for i, r in enumerate(rows)) + 2 * CELL_MX + 0.04) for j, f in enumerate(floor)]
        for _ in range(n):
            excess = sum(max(0.0, x - c) for x, c in zip(ws, nat))
            short = [j for j in range(n) if ws[j] < nat[j] - 1e-6]
            if excess < 1e-6:
                break
            ws = [min(x, c) for x, c in zip(ws, nat)]
            if not short:
                ws = [x + excess * c / sum(nat) for x, c in zip(ws, nat)]
                break
            for j in short:
                ws[j] += excess * weight[j] / sum(weight[k] for k in short)

        def cost(c):
            hs = row_heights(rows, c, pt)
            return (round(sum(hs), 3), sum(n_lines(cell(r, j), c[j] - 2 * CELL_MX, pt, cell_bold(rows, i, j))
                                           for i, r in enumerate(rows) for j in range(n)))
        best = cost(ws)
        for _ in range(40):
            move = None
            for step in (w / 60, w / 20):
                for a in range(n):
                    if ws[a] - step < floor[a]:
                        continue
                    for z in range(n):
                        if z == a:
                            continue
                        c = ws[:]
                        c[a] -= step
                        c[z] += step
                        k = cost(c)
                        if k < best and (move is None or k < move[0]):
                            move = (k, c)
            if not move:
                break
            best, ws = move
    _COLS[key] = ws
    return ws


def img_size(b, w, body):
    h = min(w * b["ar"], IMG_MAX_H * body / BODY_MAX)
    return h / b["ar"], h


# Diagram geometry: boxes in inches relative to the block's top-left corner.
DG_PAD_X, DG_PAD_Y, DG_VGAP, DG_HGAP, DG_MIN_GAP, DG_MAX_GAP = 0.14, 0.08, 0.45, 0.5, 0.7, 1.6
_DIAG: dict = {}


def diagram_layout(b, w, pt):
    key = (id(b), round(w, 3), pt)
    if key in _DIAG:
        return _DIAG[key]
    rank = rank_nodes(b)
    layers: list[list[str]] = [[] for _ in range(max(rank.values()) + 1)]
    for n in b["nodes"]:
        layers[rank[n["id"]]].append(n["id"])
    preds = {n["id"]: [e["a"] for e in b["edges"] if e["b"] == n["id"] and rank[e["a"]] < rank[n["id"]]]
             for n in b["nodes"]}
    for k in range(1, len(layers)):
        idx = {v: i for i, v in enumerate(layers[k - 1])}
        layers[k].sort(key=lambda v: sum(idx[p] for p in preds[v] if p in idx) / max(1, len(preds[v])) if preds[v]
                       else len(idx))
    sub_pt = max(14.0 if pt >= 15 else 12.0, pt * 0.85) if pt >= 12 else pt   # descriptions stay off the warn band
    lab_w = {}
    for e in b["edges"]:
        if e["label"]:
            gap = (rank[e["b"]] - rank[e["a"]]) if e["b"] in rank else 1
            lab_w[(rank[e["a"]], max(gap, 1))] = max(lab_w.get((rank[e["a"]], max(gap, 1)), 0),
                                                     longest_line_w(e["label"], pt) + 0.5)
    nodes = {n["id"]: n for n in b["nodes"]}
    natural = max(max(longest_line_w(n["label"], pt), longest_line_w(n["sub"], sub_pt) if n["sub"] else 0)
                  for n in b["nodes"]) + 2 * DG_PAD_X
    word = max(max(longest_word(n["label"], pt), longest_word(n["sub"], sub_pt) if n["sub"] else 0)
               for n in b["nodes"]) + 2 * DG_PAD_X
    L = len(layers)
    if b["dir"] == "LR":
        gaps = [max(DG_MIN_GAP, lab_w.get((k, 1), 0)) for k in range(L - 1)]
        bw = max(word, min(natural, (w - sum(gaps)) / L))
        if L > 1:     # spare width goes to the gaps, so arrows and their labels get room
            spare = w - L * bw - sum(gaps)
            gaps = [g + max(0.0, min(spare / (L - 1), DG_MAX_GAP - g)) for g in gaps]
    else:
        widest = max(len(l) for l in layers)
        bw = max(word, min(natural, (w - (widest - 1) * DG_HGAP) / widest))
    tw = bw - 2 * DG_PAD_X

    def box_h(n):
        h = n_lines(n["label"], tw, pt) * line_in(pt)
        if n["sub"]:
            h += n_lines(n["sub"], tw, sub_pt) * line_in(sub_pt) + 0.04
        return h + 2 * DG_PAD_Y + 0.04
    bh = max(box_h(n) for n in b["nodes"])
    box = {}
    if b["dir"] == "LR":
        col_h = [len(l) * bh + (len(l) - 1) * DG_VGAP for l in layers]
        H = max(col_h)
        total_w = L * bw + sum(gaps)
        x = max(0.0, (w - total_w) / 2)
        for k, layer in enumerate(layers):
            y = (H - col_h[k]) / 2
            for v in layer:
                box[v] = (x, y, bw, bh)
                y += bh + DG_VGAP
            x += bw + (gaps[k] if k < L - 1 else 0)
    else:
        rgap = [max(DG_MIN_GAP, (line_in(pt) + 0.45) if any(lab_w.get((k, g)) for g in range(1, L)) else 0)
                for k in range(L - 1)]
        y = 0.0
        for k, layer in enumerate(layers):
            row_w = len(layer) * bw + (len(layer) - 1) * DG_HGAP
            x = (w - row_w) / 2
            for v in layer:
                box[v] = (x, y, bw, bh)
                x += bw + DG_HGAP
            y += bh + (rgap[k] if k < L - 1 else 0)
        H = y
        total_w = max(len(l) * bw + (len(l) - 1) * DG_HGAP for l in layers)
    out = {"box": box, "h": H + 0.05, "w": total_w, "bw": bw, "pt": pt, "sub_pt": sub_pt, "nodes": nodes,
           "fits": total_w <= w + 0.01}
    _DIAG[key] = out
    return out


def longest_line_w(text, pt):
    return max((sum(unit_w(u, pt) for u in units(part)) + METRICS.em(" ") * pt / 72 * max(0, len(units(part)) - 1)
                for part in text.split("<br>")), default=0.0)


def measure(b, w, body):
    if b["t"] == "para":
        pt = block_pt(b, body)
        return sum(n_lines(text, w - indent_in(level, b.get("list")) - 0.1, pt, b.get("heading", False))
                   * line_in(pt) for level, _, text in b["items"]) + (len(b["items"]) - 1) * pt * 0.35 / 72 + 0.1
    if b["t"] == "code":
        pt = code_pt(b, w, body)
        return len(b["lines"]) * pt * METRICS.line["m"] / 72 + 0.25
    if b["t"] == "table":
        pt = table_pt(b, body)
        return sum(row_heights(b["rows"], col_widths(b["rows"], w, pt), pt)) + 0.02
    if b["t"] == "img":
        return img_size(b, w, body)[1]
    if b["t"] == "diagram":
        lay = diagram_layout(b, w, block_pt(b, body))
        return lay["h"] if lay["fits"] else 99.0
    if b["t"] == "cols":
        cw = (w - 0.4) / 2
        return max([stack_h(c, cw, body) for c in b["cols"]] + [0])
    raise ValueError(b["t"])


def gap_after(b):
    if b["t"] == "para" and len(b["items"]) == 1 and re.fullmatch(r"\*\*[^*]+\*\*:?", b["items"][0][2].strip()):
        return GAP * 0.5          # a bold lead-in label stays close to what it introduces
    return GAP * 1.5 if b["t"] in ("table", "img", "code", "diagram") else GAP


def flat_blocks(blocks):
    for b in blocks:
        yield b
        for c in b.get("cols", []):
            yield from flat_blocks(c)


def stack_h(blocks, w, body):
    return sum(measure(b, w, body) for b in blocks) + sum(gap_after(b) for b in blocks[:-1])


# ---------- drawing ----------

def add_runs(p, text, pt, color=None, bold=False, font=None):
    p._p.get_or_add_endParaRPr().set("sz", str(int(round(pt * 100))))   # empty cells keep the row height
    for k, chunk in enumerate(re.split(r"\*\*", text)):
        for m, piece in enumerate(re.split(r"`", chunk)):
            if not piece:
                continue
            r = p.add_run()
            r.text = piece
            r.font.size = Pt(pt)
            r.font.bold = bold or (k % 2 == 1)
            if color is not None:
                r.font.color.rgb = color
            if font or m % 2 == 1:
                r.font.name = font or MONO


def set_indent(p, level, num):
    pPr = p._p.get_or_add_pPr()
    pPr.set("marL", str(int(Inches(indent_in(level, True)))))
    pPr.set("indent", str(-int(Inches(0.28))))
    if num is None:
        etree.SubElement(pPr, qn("a:buFont")).set("typeface", "Arial")
        etree.SubElement(pPr, qn("a:buChar")).set("char", "\u2022")
    else:
        etree.SubElement(pPr, qn("a:buNone"))


def textbox(slide, x, y, w, h):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(0.05)
    tf.margin_top = tf.margin_bottom = Inches(0.02)
    return tb, tf


A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"


def _tcpr(fill, gutter):
    ln = "".join(f'<a:{t} w="{gutter}" cmpd="sng"><a:solidFill><a:schemeClr val="bg1"/></a:solidFill></a:{t}>'
                 for t in ("lnL", "lnR", "lnT", "lnB"))
    return etree.fromstring(f'<a:tcPr xmlns:a="{A_NS}">{ln}<a:solidFill>{fill}</a:solidFill></a:tcPr>')


class TableLook:
    """Cell styling copied from a sample table in the template (header, first column, body cells), or a
    built-in look: accent header, light body, gutters in the slide background colour (bg1), no banding."""

    def __init__(self, sample=None):
        self.tblPr = None
        if sample is not None:
            self.tblPr = copy.deepcopy(sample.find(qn("a:tblPr")))
            rows = sample.findall(qn("a:tr"))

            def proto(r, c):
                tcs = rows[r].findall(qn("a:tc"))
                p = tcs[min(c, len(tcs) - 1)].find(qn("a:tcPr"))
                return copy.deepcopy(p) if p is not None else etree.Element(qn("a:tcPr"))
            self.head, self.first, self.body = proto(0, 1), proto(1, 0), proto(1, 1)
            self.source = "template sample table"
        else:
            self.head = _tcpr('<a:schemeClr val="accent1"/>', 38100)
            self.first = _tcpr('<a:schemeClr val="accent1"><a:lumMod val="20000"/><a:lumOff val="80000"/></a:schemeClr>',
                               38100)
            self.body = _tcpr('<a:schemeClr val="bg1"><a:lumMod val="95000"/></a:schemeClr>', 38100)
            self.source = "built-in"

    def apply(self, table):
        t = table._tbl
        if self.tblPr is not None:
            t.replace(t.tblPr, copy.deepcopy(self.tblPr))
        t.tblPr.set("firstRow", "1")
        t.tblPr.set("bandRow", "0")
        for r, row in enumerate(table.rows):
            for c, cl in enumerate(row.cells):
                tc = cl._tc
                tc.replace(tc.get_or_add_tcPr(), copy.deepcopy(self.head if r == 0 else self.first if c == 0 else self.body))


def template_tables(prs):
    """Sample tables (header row, at least 2x2) on the template's own slides, before those are removed."""
    found = []
    for slide in prs.slides:
        for tbl in slide.shapes._spTree.iter(qn("a:tbl")):
            pr, rows = tbl.find(qn("a:tblPr")), tbl.findall(qn("a:tr"))
            if pr is not None and pr.get("firstRow") == "1" and len(rows) >= 2 and len(rows[0].findall(qn("a:tc"))) >= 2:
                found.append((str(slide.slide_layout.slide_master.part.partname), pr.get("bandRow") == "1",
                              copy.deepcopy(tbl)))
    return found


def pick_table_look(prs, master) -> TableLook:
    name = str(master.part.partname)
    cands = sorted(getattr(prs, "_deck_tables", []), key=lambda t: (t[0] != name, t[1]))
    return TableLook(cands[0][2] if cands else None)


SITES = {0: lambda x, y, w, h: (x + w / 2, y), 1: lambda x, y, w, h: (x, y + h / 2),
         2: lambda x, y, w, h: (x + w / 2, y + h), 3: lambda x, y, w, h: (x + w, y + h / 2)}


def edge_sites(lr, a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    if ax + aw <= bx:
        return 3, 1
    if bx + bw <= ax:
        return 1, 3
    if ay + ah <= by:
        return 2, 0
    if by + bh <= ay:
        return 0, 2
    return (3, 1) if lr else (2, 0)


def draw_diagram(slide, b, x, y, w, pt):
    lay = diagram_layout(b, w, pt)
    shapes = {}
    for n in b["nodes"]:
        bx, by, bw, bh = lay["box"][n["id"]]
        kind = {"diamond": MSO_SHAPE.HEXAGON, "round": MSO_SHAPE.ROUNDED_RECTANGLE}.get(n["shape"], MSO_SHAPE.RECTANGLE)
        sh = slide.shapes.add_shape(kind, Inches(x + bx), Inches(y + by), Inches(bw), Inches(bh))
        sh.name = f"diagram node {n['id']}"
        sh.shadow.inherit = False
        sh.fill.solid()
        sh.fill.fore_color.theme_color = MSO_THEME_COLOR.ACCENT_1
        if not n["accent"]:
            sh.fill.fore_color.brightness = 0.8
        sh.line.color.theme_color = MSO_THEME_COLOR.ACCENT_1
        sh.line.width = Pt(1.25)
        tf = sh.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = Inches(DG_PAD_X)
        tf.margin_top = tf.margin_bottom = Inches(DG_PAD_Y)
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        color = LIGHT_TEXT if n["accent"] else DARK_TEXT
        parts = [(t, pt, color) for t in n["label"].split("<br>")]
        if n["sub"]:
            parts.append((n["sub"], lay["sub_pt"], LIGHT_TEXT if n["accent"] else GRAY))
        for k, (t, size, c) in enumerate(parts):
            p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
            p.alignment = PP_ALIGN.CENTER
            add_runs(p, t, size, color=c)
        shapes[n["id"]] = sh
    for e in b["edges"]:
        A, B = lay["box"][e["a"]], lay["box"][e["b"]]
        ia, ib = edge_sites(b["dir"] == "LR", A, B)
        (x1, y1), (x2, y2) = SITES[ia](*A), SITES[ib](*B)
        c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x + x1), Inches(y + y1),
                                       Inches(x + x2), Inches(y + y2))
        c.name = f"diagram edge {e['a']}-{e['b']}"
        if shapes[e["a"]].auto_shape_type != MSO_SHAPE.HEXAGON:
            c.begin_connect(shapes[e["a"]], ia)
        if shapes[e["b"]].auto_shape_type != MSO_SHAPE.HEXAGON:
            c.end_connect(shapes[e["b"]], ib)
        c.line.color.theme_color = MSO_THEME_COLOR.TEXT_1
        c.line.color.brightness = 0.35
        c.line.width = Pt(2.25 if e["thick"] else 1.5)
        ln = c.line._get_or_add_ln()
        if e["dashed"]:
            etree.SubElement(ln, qn("a:prstDash")).set("val", "dash")
        if e["arrow"]:
            end = etree.SubElement(ln, qn("a:tailEnd"))
            end.set("type", "triangle")
            end.set("w", "med")
            end.set("len", "med")
        if e["label"]:
            lw = longest_line_w(e["label"], pt) + 0.16
            lh = n_lines(e["label"], lw, pt) * line_in(pt) + 0.06
            tb, tf = textbox(slide, x + (x1 + x2) / 2 - lw / 2, y + (y1 + y2) / 2 - lh / 2, lw, lh)
            tb.name = f"diagram label {e['a']}-{e['b']}"
            tb.fill.solid()
            tb.fill.fore_color.theme_color = MSO_THEME_COLOR.BACKGROUND_1
            tf.margin_left = tf.margin_right = Inches(0.03)
            tf.vertical_anchor = MSO_ANCHOR.MIDDLE
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER
            add_runs(p, e["label"].replace("<br>", " "), pt, color=GRAY)


def draw(slide, b, x, y, w, body, look):
    h = measure(b, w, body)
    if b["t"] == "para":
        pt = block_pt(b, body)
        _, tf = textbox(slide, x, y, w, h)
        for k, (level, num, text) in enumerate(b["items"]):
            p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
            if k < len(b["items"]) - 1:
                p.space_after = Pt(pt * 0.35)
            if b.get("list"):
                set_indent(p, level, num)
                if num:
                    text = f"{num} {text}"
            add_runs(p, text, pt, color=GRAY if b.get("note") else None, bold=b.get("heading", False))
    elif b["t"] == "code":
        pt = code_pt(b, w, body)
        tb, tf = textbox(slide, x, y, w, h)
        tb.fill.solid()
        tb.fill.fore_color.rgb = CODE_BG
        tf.margin_left = tf.margin_right = Inches(0.15)
        tf.margin_top = tf.margin_bottom = Inches(0.1)
        tf.word_wrap = False
        for k, line in enumerate(b["lines"]):
            p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
            r = p.add_run()
            r.text = line if line else " "
            r.font.size = Pt(pt)
            r.font.name = MONO
            r.font.color.rgb = DARK_TEXT
    elif b["t"] == "table":
        pt = table_pt(b, body)
        rows = b["rows"]
        widths = col_widths(rows, w, pt)
        hs = row_heights(rows, widths, pt)
        tbl = slide.shapes.add_table(len(rows), len(widths), Inches(x), Inches(y), Inches(w), Inches(sum(hs))).table
        look.apply(tbl)
        for j, cw in enumerate(widths):
            tbl.columns[j].width = Inches(cw)
        for r in range(len(rows)):
            tbl.rows[r].height = Inches(hs[r])
            for j in range(len(widths)):
                cl = tbl.cell(r, j)
                cl.margin_left = cl.margin_right = Inches(CELL_MX)
                cl.margin_top = cl.margin_bottom = Inches(CELL_MY)
                cl.vertical_anchor = MSO_ANCHOR.MIDDLE if r == 0 else MSO_ANCHOR.TOP
                tf = cl.text_frame
                tf.word_wrap = True
                for k, part in enumerate(cell(rows[r], j).split("<br>")):
                    p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
                    add_runs(p, part, pt, bold=cell_bold(rows, r, j), color=LIGHT_TEXT if r == 0 else DARK_TEXT)
    elif b["t"] == "img":
        iw, ih = img_size(b, w, body)
        slide.shapes.add_picture(b["path"], Inches(x + (w - iw) / 2), Inches(y), Inches(iw), Inches(ih))
    elif b["t"] == "diagram":
        draw_diagram(slide, b, x, y, w, block_pt(b, body))
    elif b["t"] == "cols":
        cw = (w - 0.4) / 2
        for c, blocks in enumerate(b["cols"]):
            cy = y
            for sub in blocks:
                cy = draw(slide, sub, x + c * (cw + 0.4), cy, cw, body, look) + gap_after(sub)
    return y + h


# ---------- templates ----------

def open_template(path: str) -> Presentation:
    data = Path(path).read_bytes()
    if path.lower().endswith((".potx", ".potm")):
        zin, buf = zipfile.ZipFile(io.BytesIO(data)), io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zout:
            for it in zin.infolist():
                d = zin.read(it.filename)
                if it.filename == "[Content_Types].xml":
                    d = d.replace(b"presentationml.template.main+xml", b"presentationml.presentation.main+xml")
                zout.writestr(it, d)
        data = buf.getvalue()
    prs = Presentation(io.BytesIO(data))
    prs._deck_tables = template_tables(prs)
    lst = prs.slides._sldIdLst
    for sid in list(lst):
        prs.part.drop_rel(sid.rId)
        lst.remove(sid)
    return prs


def all_layouts(prs):
    return [l for m in prs.slide_masters for l in m.slide_layouts]


def ph_types(layout):
    return {ph.placeholder_format.type for ph in layout.placeholders}


def title_ph(layout):
    for ph in layout.placeholders:
        if ph.placeholder_format.type in (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE):
            return ph
    return None


def theme_xml(master) -> str:
    part = next(r.target_part for r in master.part.rels.values() if r.reltype.endswith("/theme"))
    return part.blob.decode("utf-8", "ignore")


def theme_font(master, kind="minor") -> str:
    m = re.search(rf'<a:{kind}Font>\s*<a:latin typeface="([^"]*)"', theme_xml(master))
    return m.group(1) if m else "Calibri"


def bg_luminance(layout) -> float:
    """Luminance 0..1 of the layout background; 1.0 when it cannot be resolved."""
    master = layout.slide_master
    bg = layout._element.find(".//" + qn("p:bg"))
    if bg is None:
        bg = master._element.find(".//" + qn("p:bg"))
    if bg is None:
        return 1.0
    clr = bg.find(".//" + qn("a:srgbClr"))
    hexv = clr.get("val") if clr is not None else None
    if hexv is None:
        sc = bg.find(".//" + qn("a:schemeClr"))
        if sc is None:
            return 1.0
        cmap = master._element.find(qn("p:clrMap"))
        name = cmap.get(sc.get("val"), sc.get("val")) if cmap is not None else sc.get("val")
        m = re.search(rf'<a:{name}>\s*<a:\w+ (?:val="(\w+)")?(?: ?lastClr="(\w+)")?', theme_xml(master))
        hexv = m and (m.group(2) or m.group(1))
        if not hexv or len(hexv) != 6:
            return 1.0
    r, g, b = (int(hexv[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def pick_layouts(prs, args):
    layouts = all_layouts(prs)
    by_name = {l.name: l for l in reversed(layouts)}
    sh = Emu(prs.slide_height).inches
    content_like = {PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT, PP_PLACEHOLDER.SUBTITLE, PP_PLACEHOLDER.PICTURE,
                    PP_PLACEHOLDER.TABLE, PP_PLACEHOLDER.CHART}

    def named(n):
        if n not in by_name:
            sys.exit(f"layout not found: {n!r}; use --list-layouts")
        return by_name[n]

    def first(pred):
        return next((l for l in layouts if pred(l)), None)

    def top(l):
        t = title_ph(l)
        return Emu(t.top).inches if t is not None else 99

    def title_only(l):
        return title_ph(l) is not None and not (ph_types(l) & content_like) and top(l) < 1.5 \
            and not re.search(r"hidden|end|thank", l.name, re.I)

    content = named(args.layout_content) if args.layout_content else (
        first(lambda l: title_only(l) and bg_luminance(l) > 0.5)
        or first(title_only)
        or first(lambda l: title_ph(l) is not None and top(l) < 1.5))
    title = named(args.layout_title) if args.layout_title else (
        first(lambda l: re.search(r"title", l.name, re.I) and title_ph(l) is not None and top(l) > sh * 0.25
              and not re.search(r"divider|section|agenda|end", l.name, re.I)) or content)
    divider = named(args.layout_divider) if args.layout_divider else (
        first(lambda l: re.search(r"divider|section", l.name, re.I) and title_ph(l) is not None
              and not re.search(r"index", l.name, re.I)) or title)
    return {"content": content, "lead": title, "divider": divider}


def inherited_title_pt(layout) -> float:
    for el in (title_ph(layout)._element, ):
        for rpr in el.iter(qn("a:defRPr"), qn("a:rPr"), qn("a:endParaRPr")):
            if rpr.get("sz"):
                return int(rpr.get("sz")) / 100
    ts = layout.slide_master._element.find(".//" + qn("p:titleStyle"))
    if ts is not None:
        d = ts.find(".//" + qn("a:defRPr"))
        if d is not None and d.get("sz"):
            return int(d.get("sz")) / 100
    return 32.0


def fill_title(slide, layout, text):
    ph = next((p for p in slide.placeholders
               if p.placeholder_format.type in (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE)), None)
    if ph is None:
        return None
    ph.text_frame.text = text
    w, h = Emu(ph.width).inches, Emu(ph.height).inches
    pt = inherited_title_pt(layout)
    while pt > 18 and n_lines(text, w - 0.2, pt, metrics=TITLE_METRICS) * pt * TITLE_METRICS.line["r"] / 72 \
            > max(h, pt * 1.25 / 72):
        pt -= 1
    if pt < inherited_title_pt(layout):
        for r in ph.text_frame.paragraphs[0].runs:
            r.font.size = Pt(pt)
    return ph


def place_number(slide, layout):
    for ph in layout.placeholders:
        if ph.placeholder_format.type == PP_PLACEHOLDER.SLIDE_NUMBER:
            slide.shapes._spTree.append(copy.deepcopy(ph._element))
            return


def strip_empty_placeholders(slide, keep):
    for ph in list(slide.placeholders):
        if ph.shape_id not in keep:
            ph._element.getparent().remove(ph._element)


def body_text(blocks) -> list[str]:
    out = []
    for b in blocks:
        if b["t"] == "para":
            out += [t for _, _, t in b["items"]]
        elif b["t"] == "cols":
            for c in b["cols"]:
                out += body_text(c)
    return out


# ---------- slides ----------

def role_of(s, i, in_backup):
    if "divider" in s["classes"] or (s["title"].strip().lower() == "backup" and not s["paginate"]):
        return "divider"
    if i == 0 and ("lead" in s["classes"] or not s["paginate"]) or "lead" in s["classes"]:
        return "lead"
    return "content"


def slide_min_pt(slide):
    sizes = []
    for shape in slide.shapes:
        if shape.name == "deck-number" or shape.is_placeholder and \
                shape.placeholder_format.type == PP_PLACEHOLDER.SLIDE_NUMBER:
            continue
        frames = []
        if shape.has_text_frame:
            frames.append(shape.text_frame)
        if shape.has_table:
            frames += [c.text_frame for r in shape.table.rows for c in r.cells]
        for tf in frames:
            for p in tf.paragraphs:
                for r in p.runs:
                    if r.font.size and r.text.strip():
                        sizes.append(r.font.size.pt)
    return round(min(sizes), 1) if sizes else None


def build(src: Path, out: Path, args) -> list[dict]:
    prs = open_template(args.template) if args.template else Presentation()
    if not args.template:
        prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    SW, SH = Emu(prs.slide_width).inches, Emu(prs.slide_height).inches
    layouts = pick_layouts(prs, args) if args.template else None
    global CHAR_W, METRICS, TITLE_METRICS
    master = (layouts["content"] if layouts else prs.slide_layouts[6]).slide_master
    font, title_font = theme_font(master), theme_font(master, "major")
    CHAR_W = getattr(args, "char_w", None) or FONT_W.get(font.lower(), 0.52)
    extra = list(getattr(args, "measure_fonts", None) or [])
    lo = bool(getattr(args, "font_lines", False))
    METRICS, TITLE_METRICS = Metrics([font] + extra, font_lines=lo), Metrics([title_font] + extra, font_lines=lo)
    for c in (_LINES, _COLS, _DIAG):
        c.clear()
    look = pick_table_look(prs, master)
    blank = None if args.template else prs.slide_layouts[6]
    report, in_backup = [], False
    for n, raw in enumerate(split_slides(src.read_text(encoding="utf-8")), start=1):
        s = parse_slide(raw, src.parent)
        role = role_of(s, n - 1, in_backup)
        if role == "divider" and ("backup" in s["classes"] or s["title"].strip().lower() == "backup"):
            in_backup = True
        layout = layouts[role] if layouts else blank
        slide = prs.slides.add_slide(layout)
        if s["notes"]:
            slide.notes_slide.notes_text_frame.text = s["notes"]
        entry = {"slide": n, "role": "backup" if in_backup and role == "content" else role,
                 "title": s["title"], "notes": bool(s["notes"]), "body_pt": BODY_MAX, "fits": True,
                 "native": sorted(b["kind"] for b in flat_blocks(s["blocks"]) if b.get("kind"))}

        if role in ("lead", "divider"):
            if layouts:
                keep = set()
                tph = fill_title(slide, layout, s["title"])
                if tph is not None:
                    keep.add(tph.shape_id)
                texts = body_text(s["blocks"])
                if texts:
                    t_top = Emu(tph.top).inches if tph is not None else 0
                    cands = sorted((p for p in slide.placeholders if p.shape_id not in keep and
                                    p.placeholder_format.type in (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.SUBTITLE)),
                                   key=lambda p: (Emu(p.top).inches < t_top, Emu(p.top).inches))
                    if cands:
                        tf = cands[0].text_frame
                        tf.text = ""
                        for k, t in enumerate(texts):
                            add_runs(tf.paragraphs[0] if k == 0 else tf.add_paragraph(), t,
                                     max(14, 20 - 2 * k))
                        keep.add(cands[0].shape_id)
                strip_empty_placeholders(slide, keep)
                if s["paginate"]:
                    place_number(slide, layout)
            else:
                band = slide.shapes.add_shape(1, 0, Inches(SH / 2 + 0.9), prs.slide_width, Inches(0.06))
                band.fill.solid()
                band.fill.fore_color.rgb = NAVY
                band.line.fill.background()
                _, tf = textbox(slide, 0.6, SH / 2 - 1.1, SW - 1.2, 1.9)
                tf.vertical_anchor = MSO_ANCHOR.BOTTOM
                add_runs(tf.paragraphs[0], s["title"], 40, color=NAVY, bold=True)
                y = SH / 2 + 1.2
                for b in s["blocks"]:
                    b["size"] = ""
                    y = draw(slide, b, 0.6, y, SW - 1.2, BODY_MAX, look) + 0.1
            entry["min_pt"] = slide_min_pt(slide)
            report.append(entry)
            continue

        if layouts:
            tph = fill_title(slide, layout, s["title"])
            strip_empty_placeholders(slide, {tph.shape_id} if tph is not None else set())
            if s["paginate"]:
                place_number(slide, layout)
            left = Emu(tph.left).inches if tph is not None else 0.5
            cw = Emu(tph.width).inches if tph is not None else SW - 1.0
            top = (Emu(tph.top + tph.height).inches if tph is not None else 1.2) + 0.15
            bottom = SH - 0.6
        else:
            left, cw = 0.6, SW - 1.2
            title_h = n_lines(s["title"], cw - 0.1, 30, True, TITLE_METRICS) * 30 * TITLE_METRICS.line["b"] / 72 + 0.1
            _, tf = textbox(slide, left, 0.38, cw, title_h)
            add_runs(tf.paragraphs[0], s["title"], 30, color=NAVY, bold=True)
            top = 0.38 + title_h + 0.12
            bottom = SH - 0.45
            if s["paginate"]:
                nb, tf = textbox(slide, SW - 1.0, SH - 0.42, 0.6, 0.3)
                nb.name = "deck-number"
                tf.paragraphs[0].alignment = PP_ALIGN.RIGHT
                add_runs(tf.paragraphs[0], str(n), 11, color=GRAY)
        avail = bottom - top
        body = BODY_MAX
        while stack_h(s["blocks"], cw, body) > avail * FILL and body > BODY_MIN:
            body -= BODY_STEP
        y = top
        for b in s["blocks"]:
            y = draw(slide, b, left, y, cw, body, look) + gap_after(b)
        entry.update(body_pt=body, fits=stack_h(s["blocks"], cw, body) <= avail * FILL,
                     min_pt=slide_min_pt(slide))
        report.append(entry)
    prs.save(out)
    return report


def template_font(template: str | None) -> str:
    prs = open_template(template) if template else Presentation()
    layout = pick_layouts(prs, argparse.Namespace(layout_content=None, layout_title=None, layout_divider=None))["content"] \
        if template else prs.slide_layouts[6]
    return theme_font(layout.slide_master)


def list_layouts(path):
    prs = open_template(path)
    for mi, m in enumerate(prs.slide_masters):
        for l in m.slide_layouts:
            kinds = ",".join(sorted(str(t).split(" ")[0].split(".")[-1] for t in ph_types(l)))
            print(f"master {mi}: {l.name!r}  [{kinds}]")
    chosen = pick_layouts(prs, argparse.Namespace(layout_content=None, layout_title=None, layout_divider=None))
    print("\nauto-picked: " + ", ".join(f"{k}={v.name!r} (background {'light' if bg_luminance(v) > 0.5 else 'dark'})"
                                     for k, v in chosen.items()))
    print(f"theme body font: {theme_font(chosen['content'].slide_master)}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("deck", nargs="?")
    ap.add_argument("-o", "--out")
    ap.add_argument("--template")
    ap.add_argument("--layout-content")
    ap.add_argument("--layout-title")
    ap.add_argument("--layout-divider")
    ap.add_argument("--report", help="write per-slide report as JSON")
    ap.add_argument("--char-w", type=float, help="average glyph width in em (default: from the theme font)")
    ap.add_argument("--list-layouts", metavar="TEMPLATE")
    args = ap.parse_args(argv)
    if args.list_layouts:
        list_layouts(args.list_layouts)
        return 0
    if not args.deck:
        ap.error("deck is required")
    src = Path(args.deck)
    out = Path(args.out or src.with_suffix(".pptx"))
    report = build(src, out, args)
    print(f"{'slide':>5} {'role':8} {'body':>5} {'min pt':>6} fits  title")
    for r in report:
        print(f"{r['slide']:>5} {r['role']:8} {r['body_pt']:>5} {str(r.get('min_pt')):>6} "
              f"{'yes ' if r['fits'] else 'NO  '} {r['title'][:60]}")
    if args.report:
        Path(args.report).write_text(json.dumps(report, indent=1))
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
