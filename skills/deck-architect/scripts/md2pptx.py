#!/usr/bin/env python3
"""Convert a deck-architect Marp deck to an editable PowerPoint file.

Native text boxes, tables and pictures (not screenshots), speaker notes,
auto-fit by scaling, optional corporate template (.potx/.pptx).
Supports the Markdown subset listed in references/slides.md.

Usage:
  md2pptx.py DECK.md -o DECK.pptx [--template T.potx] [--report R.json]
             [--layout-content NAME] [--layout-title NAME] [--layout-divider NAME]
  md2pptx.py --list-layouts T.potx

Needs python-pptx (e.g. `uv run --with python-pptx python md2pptx.py ...`).
"""
from __future__ import annotations

import argparse
import copy
import io
import json
import re
import sys
import zipfile
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import PP_PLACEHOLDER
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.parts.image import Image as PptxImage
from pptx.util import Emu, Inches, Pt

NAVY = RGBColor(0x1F, 0x38, 0x64)
GRAY = RGBColor(0x59, 0x59, 0x59)
CODE_BG = RGBColor(0xF3, 0xF4, 0xF6)
GAP = 0.15
BASE = {"para": 20, "table": 15, "code": 15}
SIZE = {"": 1.0, "small": 0.87, "tiny": 0.76}
CHAR_W = 0.45        # average glyph width in em; set from the theme font in build()
FONT_W = {"calibri": 0.45, "carlito": 0.45, "aptos": 0.49, "segoe ui": 0.5, "arial": 0.5, "liberation sans": 0.5,
          "helvetica": 0.5, "open sans": 0.53, "verdana": 0.58, "dejavu sans": 0.55, "noto sans": 0.52}
DARK_TEXT = RGBColor(0x1F, 0x1F, 0x1F)
LIGHT_TEXT = RGBColor(0xFF, 0xFF, 0xFF)
CODE_CHAR_W = 0.62   # monospace; LibreOffice substitutes a wider font for Consolas
MAX_SCALE = 1.25     # never blow text up beyond 25 % of the base size
IMG_MAX_H = 4.6      # inches at scale 1.0
CELL_MX, CELL_MY = 0.08, 0.04
MONO = "Consolas"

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
            if lang == "mermaid":
                print("warning: mermaid block shown as code; run build_deck.py to render diagrams", file=sys.stderr)
            blocks.append({"t": "code", "lines": lines[i + 1:j] or [""], "size": size})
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


def n_lines(text, width_in, pt, cw=CHAR_W):
    cpl = max(1, int(width_in * 72 / (pt * cw)))
    total = 0
    for part in text.split("<br>"):
        words, line, cnt = plain(part).split(), 0, 1
        for w in words:
            add = len(w) + (1 if line else 0)
            if line + add > cpl and line:
                cnt += 1
                line = len(w)
            else:
                line += add
        total += cnt
    return total


def para_pt(b, scale):
    return BASE["para"] * SIZE[b["size"]] * scale * (0.85 if b.get("note") else 1)


def indent_in(level, listy):
    return (0.32 + 0.35 * level) if listy else 0.0


def code_pt(b, w, scale):
    longest = max(len(l) for l in b["lines"]) or 1
    fit = (w - 0.35) * 72 / (longest * CODE_CHAR_W)
    return min(BASE["code"] * SIZE[b["size"]] * scale, fit)


def table_pt(b, scale):
    return BASE["table"] * SIZE[b["size"]] * scale


def col_widths(rows, w, pt=13):
    n = max(len(r) for r in rows)
    weight = []
    for j in range(n):
        longest = max([len(p) for r in rows if j < len(r) for p in plain(r[j]).split("<br>")] + [0])
        weight.append(min(max(longest, 4), 48) + 4)
    ws = [w * x / sum(weight) for x in weight]
    need = []
    for j in range(n):
        word = max((len(t) for r in rows if j < len(r) for t in plain(r[j]).replace("<br>", " ").split()), default=1)
        need.append(word * pt * (CHAR_W + 0.11) / 72 + 2 * CELL_MX + 0.05)
    for _ in range(20):
        short = [j for j in range(n) if ws[j] < need[j]]
        if not short:
            break
        for j in short:
            ws[j] = need[j]
        rest = [j for j in range(n) if j not in short and ws[j] > need[j]]
        over = sum(ws) - w
        pool = sum(ws[j] - need[j] for j in rest)
        if pool <= 0:
            break
        for j in rest:
            ws[j] -= over * (ws[j] - need[j]) / pool
    k = w / sum(ws)
    return [x * k for x in ws]


def row_heights(b, widths, scale):
    pt = table_pt(b, scale)
    hs = []
    for i, r in enumerate(b["rows"]):
        cw = CHAR_W * (1.1 if i == 0 else 1.0)   # header row is bold
        lines = max(n_lines(r[j] if j < len(r) else "", widths[j] - 2 * CELL_MX, pt, cw) for j in range(len(widths)))
        hs.append(lines * pt * 1.2 / 72 + 2 * CELL_MY + 0.03)
    return hs


def img_size(b, w, scale):
    h = min(w * b["ar"], IMG_MAX_H * scale)
    return h / b["ar"], h


def measure(b, w, scale):
    if b["t"] == "para":
        pt = para_pt(b, scale)
        return sum(n_lines(text, w - indent_in(level, b.get("list")) - 0.1, pt) * pt * 1.2 / 72 + pt * 0.35 / 72
                   for level, _, text in b["items"]) + 0.1
    if b["t"] == "code":
        return len(b["lines"]) * code_pt(b, w, scale) * 1.2 / 72 + 0.3
    if b["t"] == "table":
        return sum(row_heights(b, col_widths(b["rows"], w, table_pt(b, scale)), scale)) + 0.02
    if b["t"] == "img":
        return img_size(b, w, scale)[1]
    if b["t"] == "cols":
        cw = (w - 0.4) / 2
        return max([stack_h(c, cw, scale) for c in b["cols"]] + [0])
    raise ValueError(b["t"])


def gap_after(b):
    return GAP * 1.5 if b["t"] in ("table", "img", "code") else GAP


def stack_h(blocks, w, scale):
    return sum(measure(b, w, scale) for b in blocks) + sum(gap_after(b) for b in blocks[:-1])


# ---------- drawing ----------

def add_runs(p, text, pt, color=None, bold=False, font=None):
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


def draw(slide, b, x, y, w, scale, theme):
    h = measure(b, w, scale)
    if b["t"] == "para":
        pt = para_pt(b, scale)
        _, tf = textbox(slide, x, y, w, h)
        for k, (level, num, text) in enumerate(b["items"]):
            p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
            p.space_after = Pt(pt * 0.35)
            if b.get("list"):
                set_indent(p, level, num)
                if num:
                    text = f"{num} {text}"
            add_runs(p, text, pt, color=GRAY if b.get("note") else None, bold=b.get("heading", False))
    elif b["t"] == "code":
        pt = code_pt(b, w, scale)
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
        pt = table_pt(b, scale)
        widths = col_widths(b["rows"], w, pt)
        hs = row_heights(b, widths, scale)
        rows, cols = len(b["rows"]), len(widths)
        tbl = slide.shapes.add_table(rows, cols, Inches(x), Inches(y), Inches(w), Inches(sum(hs))).table
        for j, cw in enumerate(widths):
            tbl.columns[j].width = Inches(cw)
        label_col = not b["rows"][0][0].strip()
        for r in range(rows):
            tbl.rows[r].height = Inches(hs[r])
            for j in range(cols):
                cell = tbl.cell(r, j)
                cell.margin_left = cell.margin_right = Inches(CELL_MX)
                cell.margin_top = cell.margin_bottom = Inches(CELL_MY)
                cell.vertical_anchor = MSO_ANCHOR.TOP
                text = b["rows"][r][j] if j < len(b["rows"][r]) else ""
                tf = cell.text_frame
                tf.word_wrap = True
                for k, part in enumerate(text.split("<br>")):
                    p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
                    add_runs(p, part, pt, bold=(r == 0 or (label_col and j == 0)),
                             color=LIGHT_TEXT if r == 0 else DARK_TEXT)
    elif b["t"] == "img":
        iw, ih = img_size(b, w, scale)
        slide.shapes.add_picture(b["path"], Inches(x + (w - iw) / 2), Inches(y), Inches(iw), Inches(ih))
    elif b["t"] == "cols":
        cw = (w - 0.4) / 2
        for c, blocks in enumerate(b["cols"]):
            cy = y
            for sub in blocks:
                cy = draw(slide, sub, x + c * (cw + 0.4), cy, cw, scale, theme) + gap_after(sub)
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


def theme_font(master) -> str:
    m = re.search(r'<a:minorFont>\s*<a:latin typeface="([^"]*)"', theme_xml(master))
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
    while pt > 18 and n_lines(text, w - 0.2, pt, 0.5) * pt * 1.2 / 72 > max(h, pt * 1.25 / 72):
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
    global CHAR_W
    font = theme_font((layouts["content"] if layouts else prs.slide_layouts[6]).slide_master)
    CHAR_W = getattr(args, "char_w", None) or FONT_W.get(font.lower(), 0.52)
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
                 "title": s["title"], "notes": bool(s["notes"]), "scale": 1.0, "fits": True}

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
                    y = draw(slide, b, 0.6, y, SW - 1.2, 1.0, None) + 0.1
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
            lines = n_lines(s["title"], cw, 30)
            _, tf = textbox(slide, left, 0.38, cw, lines * 30 * 1.15 / 72 + 0.1)
            add_runs(tf.paragraphs[0], s["title"], 30, color=NAVY, bold=True)
            top = 0.38 + lines * 30 * 1.15 / 72 + 0.1 + 0.12
            bottom = SH - 0.45
            if s["paginate"]:
                nb, tf = textbox(slide, SW - 1.0, SH - 0.42, 0.6, 0.3)
                nb.name = "deck-number"
                tf.paragraphs[0].alignment = PP_ALIGN.RIGHT
                add_runs(tf.paragraphs[0], str(n), 11, color=GRAY)
        avail = bottom - top
        scale = MAX_SCALE
        while stack_h(s["blocks"], cw, scale) > avail * 0.97 and scale > 0.5:
            scale -= 0.03
        y = top
        for b in s["blocks"]:
            y = draw(slide, b, left, y, cw, scale, layouts) + gap_after(b)
        entry.update(scale=round(scale, 2), fits=stack_h(s["blocks"], cw, scale) <= avail * 0.97,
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
    print(f"{'slide':>5} {'role':8} {'scale':>5} {'min pt':>6} fits  title")
    for r in report:
        print(f"{r['slide']:>5} {r['role']:8} {r['scale']:>5} {str(r.get('min_pt')):>6} "
              f"{'yes ' if r['fits'] else 'NO  '} {r['title'][:60]}")
    if args.report:
        Path(args.report).write_text(json.dumps(report, indent=1))
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
