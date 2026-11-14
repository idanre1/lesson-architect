#!/usr/bin/env python3
"""Build and render-check a deck-architect deck.

1. Renders each ```mermaid block to PNG (cached by content hash) and writes a
   build copy of the deck that points at the images.
2. Builds DECK.pptx beside the deck (md2pptx.py; --template for a corporate theme).
3. Optionally builds Marp HTML (--html) and Marp PNGs with a clipping check (--marp-png).
4. Renders the PPTX to PDF with LibreOffice and checks: text off the slide or in the
   footer band, smallest font per slide, slide and notes counts.
5. Writes contact sheets (6 slides each) and per-slide PNGs for visual inspection.

Usage:
  build_deck.py DECK.md [--template T.potx] [--html] [--marp-png] [--min-pt 12]
                [--out-dir DIR] [--no-render] [--layout-content NAME] ...

Needs python-pptx, pymupdf and pillow, plus the tools from setup_tools.sh
(found through $DECK_TOOLS/env.sh or ~/.cache/deck-architect/env.sh).
Exit code 1 when a check FAILs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import md2pptx  # noqa: E402

MERMAID_RE = re.compile(r"^```mermaid[ \t]*\n(.*?)\n```[ \t]*$", re.S | re.M)
IMG_RE = re.compile(r"^(\s*!\[[^\]]*\]\()([^)\s]+)(\))", re.M)


class Report:
    def __init__(self):
        self.rows = []

    def add(self, status, name, detail=""):
        self.rows.append((status, name, "" if status == "PASS" and not name.startswith(("PowerPoint built", "Contact", "Mermaid", "Slide count")) else detail))

    def print(self):
        for s, n, d in self.rows:
            print(f"[{s}] {n}" + (f" — {d}" if d else ""))
        c = Counter(s for s, _, _ in self.rows)
        print(f"\n{c['PASS']} passed, {c['WARN']} warnings, {c['FAIL']} failed, {c['SKIP']} not run.")

    @property
    def failed(self):
        return any(s == "FAIL" for s, _, _ in self.rows)


def tool_env() -> dict:
    env = dict(os.environ)
    for cand in [os.environ.get("DECK_TOOLS", ""), str(Path.home() / ".cache" / "deck-architect")]:
        f = Path(cand) / "env.sh"
        if cand and f.exists():
            for m in re.finditer(r'^export (\w+)="(.*)"$', f.read_text(), re.M):
                env[m.group(1)] = m.group(2).replace("$PATH", env.get("PATH", ""))
            break
    return env


def run(cmd, env, cwd=None, timeout=300):
    return subprocess.run(cmd, env=env, cwd=cwd, capture_output=True, text=True, timeout=timeout)


def render_mermaid(src: Path, out: Path, env: dict, rep: Report) -> Path:
    text = src.read_text(encoding="utf-8")
    ddir = out / "diagrams"
    blocks = MERMAID_RE.findall(text)
    mmdc = shutil.which("mmdc", path=env.get("PATH"))
    cfg = out / "puppeteer.json"
    cfg.write_text(json.dumps({"args": ["--no-sandbox"]}))
    # natural size (no fit-to-800px), so placed label size can be computed from the image width
    mcfg = out / "mermaid.json"
    mcfg.write_text(json.dumps({k: {"useMaxWidth": False} for k in
                                ("flowchart", "sequence", "class", "state", "er", "gantt", "journey", "timeline")}))
    failed = []

    def replace(m):
        code = m.group(1)
        h = hashlib.sha256(code.encode()).hexdigest()[:12]
        png = ddir / f"{h}.png"
        if not png.exists():
            if not mmdc:
                failed.append("mmdc not found (run setup_tools.sh)")
                return m.group(0)
            ddir.mkdir(parents=True, exist_ok=True)
            mmd = ddir / f"{h}.mmd"
            mmd.write_text(code)
            p = run([mmdc, "-i", str(mmd), "-o", str(png), "-b", "white", "-s", "3", "-p", str(cfg), "-c", str(mcfg), "-q"], env)
            if p.returncode != 0 or not png.exists():
                failed.append(f"{h}: {(p.stderr or p.stdout).strip().splitlines()[-1:]}")
                return m.group(0)
        return f"![]({os.path.relpath(png, out)})"

    built = MERMAID_RE.sub(replace, text)
    built = IMG_RE.sub(lambda m: m.group(1) + (m.group(2) if m.group(2).startswith(("http", "/", "diagrams/"))
                                               else os.path.relpath(src.parent / m.group(2), out)) + m.group(3), built)
    if blocks:
        rep.add("FAIL" if failed else "PASS", "Mermaid diagrams rendered",
                "; ".join(failed) if failed else f"{len(blocks)} diagram(s)")
    dst = out / src.name
    dst.write_text(built, encoding="utf-8")
    return dst


def marp(build_md: Path, out: Path, env: dict, rep: Report, html: bool, png: bool):
    exe = shutil.which("marp", path=env.get("PATH"))
    if not exe:
        rep.add("SKIP", "Marp build", "marp not found (run setup_tools.sh)")
        return
    if html:
        p = run([exe, str(build_md), "--html", "--allow-local-files", "-o", str(out / (build_md.stem + ".html"))], env)
        rep.add("PASS" if p.returncode == 0 else "FAIL", "Marp HTML", "" if p.returncode == 0 else p.stderr[-300:])
    if png:
        mdir = out / "marp"
        shutil.rmtree(mdir, ignore_errors=True)
        mdir.mkdir()
        p = run([exe, str(build_md), "--html", "--allow-local-files", "--images", "png", "-o", str(mdir / "s.png")], env)
        if p.returncode != 0:
            rep.add("FAIL", "Marp PNG", p.stderr[-300:])
            return
        from PIL import Image
        clipped = []
        for f in sorted(mdir.glob("s.*.png")):
            im = Image.open(f).convert("L")
            w, h = im.size
            band = im.crop((0, int(h * 0.955), int(w * 0.88), h - 2))
            ink = sum(band.histogram()[:200])
            if ink > band.size[0] * band.size[1] * 0.002:
                clipped.append(str(int(f.name.split(".")[1])))
        rep.add("WARN" if clipped else "PASS", "Marp slides not clipped",
                "content reaches the bottom edge (Marp clips it) on slides " + ", ".join(clipped))


def check_fonts(rep: Report, report: list[dict], min_pt: float):
    tiny = [f"{r['slide']} ({r['min_pt']} pt)" for r in report if r.get("min_pt") and r["min_pt"] < min_pt]
    small = [f"{r['slide']} ({r['min_pt']} pt)" for r in report
             if r.get("min_pt") and min_pt <= r["min_pt"] < min_pt + 2 and r["role"] == "content"]
    rep.add("FAIL" if tiny else "PASS", f"Fonts at least {min_pt:g} pt",
            "split the slide or move rows to backup: " + ", ".join(tiny))
    rep.add("WARN" if small else "PASS", "Fonts comfortably readable", "close to the floor: " + ", ".join(small))


def check_diagrams(rep: Report, pptx: Path, ddir: Path, min_pt: float):
    """Mermaid text is 16 px (12 pt) at natural size and mmdc renders at 3x, so the placed label size is
    12 pt x placed width / natural width. The text is inside an image, so the font check cannot see it."""
    from pptx import Presentation
    known = {hashlib.sha1(p.read_bytes()).hexdigest(): p.name for p in ddir.glob("*.png")} if ddir.is_dir() else {}
    if not known:
        return
    small = []
    for n, slide in enumerate(Presentation(str(pptx)).slides, 1):
        for sh in slide.shapes:
            if sh.shape_type == 13 and sh.image.sha1 in known:
                mmd = ddir / (known[sh.image.sha1][:-4] + ".mmd")
                m = re.search(r"fontSize\W+(\d+)", mmd.read_text()) if mmd.exists() else None
                natural_in = sh.image.size[0] / 3 / 96
                pt = (int(m.group(1)) if m else 16) * 0.75 * (sh.width / 914400) / natural_in
                if pt < min_pt:
                    small.append(f"{n} ({pt:.1f} pt)")
    rep.add("FAIL" if small else "PASS", f"Diagram labels at least {min_pt:g} pt",
            "use flowchart LR, fewer nodes or shorter labels, or give the diagram the full slide: " + ", ".join(small))


def render_pptx(pptx: Path, out: Path, env: dict, rep: Report, report: list[dict]):
    soffice = env.get("DECK_SOFFICE") or shutil.which("soffice", path=env.get("PATH")) \
        or shutil.which("libreoffice", path=env.get("PATH"))
    if not soffice:
        rep.add("SKIP", "PowerPoint rendered", "LibreOffice not found (run setup_tools.sh); render checks not run")
        return
    home = out / "lo-home"
    home.mkdir(exist_ok=True)
    e = dict(env, HOME=str(home))
    p = run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(out), str(pptx)], e, timeout=600)
    pdf = out / (pptx.stem + ".pdf")
    if p.returncode != 0 or not pdf.exists():
        rep.add("FAIL", "PowerPoint rendered", (p.stderr or p.stdout)[-300:])
        return
    import pymupdf as fitz
    from PIL import Image, ImageDraw

    doc = fitz.open(pdf)
    rep.add("PASS" if len(doc) == len(report) else "FAIL", "Slide count",
            f"{len(doc)} rendered pages, {len(report)} slides in the deck")

    spans = []
    for i, page in enumerate(doc):
        for b in page.get_text("dict")["blocks"]:
            for l in b.get("lines", []):
                for s in l["spans"]:
                    if s["text"].strip():
                        spans.append((i, tuple(round(v) for v in s["bbox"]), s["text"].strip()))
    furniture = Counter((bb, t) for _, bb, t in spans)
    pages = max(1, len(doc))
    off, footer = [], []
    for i, bb, t in spans:
        if furniture[(bb, t)] >= max(3, pages // 2) or re.fullmatch(r"\d{1,3}", t):
            continue
        W, H = doc[i].rect.width, doc[i].rect.height
        if bb[2] > W + 1 or bb[3] > H + 1 or bb[0] < -1:
            off.append(f"slide {i + 1}: '{t[:30]}'")
        elif bb[3] > H - 0.35 * 72:
            footer.append(f"slide {i + 1}: '{t[:30]}'")
    rep.add("FAIL" if off else "PASS", "No text off the slide", "; ".join(off[:6]))
    overlaps = set()
    by_page: dict[int, list] = {}
    for i, bb, t in spans:
        if furniture[(bb, t)] < max(3, pages // 2):
            by_page.setdefault(i, []).append((bb, t))
    for i, items in by_page.items():
        for a in range(len(items)):
            for b in range(a + 1, len(items)):
                (x0, y0, x1, y1), (u0, v0, u1, v1) = items[a][0], items[b][0]
                ix, iy = min(x1, u1) - max(x0, u0), min(y1, v1) - max(y0, v0)
                if ix > 0 and iy > 0:
                    small = min((x1 - x0) * (y1 - y0), (u1 - u0) * (v1 - v0)) or 1
                    if ix * iy > 0.25 * small:
                        overlaps.add(f"slide {i + 1}: '{items[a][1][:20]}' / '{items[b][1][:20]}'")
    ov = sorted(overlaps, key=lambda s: int(s.split()[1].rstrip(":")))
    rep.add("FAIL" if ov else "PASS", "No overlapping text", "; ".join(ov[:6]) + (f" … ({len(ov)})" if len(ov) > 6 else ""))
    rep.add("WARN" if footer else "PASS", "No text in the footer band", "; ".join(sorted(set(footer))[:6]))

    pdir = out / "pages"
    shutil.rmtree(pdir, ignore_errors=True)
    pdir.mkdir()
    imgs = []
    for i, page in enumerate(doc):
        f = pdir / f"slide-{i + 1:02d}.png"
        page.get_pixmap(dpi=110).save(f)
        imgs.append(f)
    for old in out.glob("sheet-*.png"):
        old.unlink()
    per, cols = 6, 2
    for k in range(0, len(imgs), per):
        tiles = [Image.open(f) for f in imgs[k:k + per]]
        tw, th = tiles[0].size
        rows = (len(tiles) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * tw + (cols + 1) * 20, rows * (th + 40) + 20), "white")
        d = ImageDraw.Draw(sheet)
        for j, t in enumerate(tiles):
            x, y = 20 + (j % cols) * (tw + 20), 20 + (j // cols) * (th + 40)
            d.text((x, y), f"slide {k + j + 1}", fill="black")
            sheet.paste(t, (x, y + 16))
            d.rectangle([x - 1, y + 15, x + tw, y + 16 + th], outline="gray")
        sheet.save(out / f"sheet-{k // per + 1}.png")
    rep.add("PASS", "Contact sheets", f"{(len(imgs) + per - 1) // per} sheet(s) in {out}, slides in {pdir}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("deck")
    ap.add_argument("--template")
    ap.add_argument("--layout-content")
    ap.add_argument("--layout-title")
    ap.add_argument("--layout-divider")
    ap.add_argument("--out", help="PowerPoint output (default: DECK.pptx beside the deck)")
    ap.add_argument("--out-dir", help="build folder (default: DECK.build beside the deck)")
    ap.add_argument("--html", action="store_true", help="also build Marp HTML")
    ap.add_argument("--marp-png", action="store_true", help="also export Marp PNGs and check clipping")
    ap.add_argument("--min-pt", type=float, default=12)
    ap.add_argument("--char-w", type=float, help="average glyph width in em (default: from the theme font)")
    ap.add_argument("--no-render", action="store_true", help="skip the LibreOffice render checks")
    args = ap.parse_args(argv)

    src = Path(args.deck).resolve()
    out = Path(args.out_dir).resolve() if args.out_dir else src.with_suffix(".build")
    out.mkdir(parents=True, exist_ok=True)
    pptx = Path(args.out).resolve() if args.out else src.with_suffix(".pptx")
    env, rep = tool_env(), Report()

    build_md = render_mermaid(src, out, env, rep)
    font = md2pptx.template_font(args.template)
    sub = font
    if shutil.which("fc-match"):
        sub = run(["fc-match", "-f", "%{family}", font], env).stdout.split(",")[0].strip() or font
    if sub.lower() != font.lower() and not args.char_w:
        args.char_w = max(md2pptx.FONT_W.get(font.lower(), 0.52), md2pptx.FONT_W.get(sub.lower(), 0.55))
        rep.add("WARN", "Theme font installed", f"'{font}' is not installed; the render uses '{sub}', so text is "
                f"sized for the wider of the two and will look a little loose in PowerPoint")
    report = md2pptx.build(build_md, pptx, args)
    (out / "pptx-report.json").write_text(json.dumps(report, indent=1))
    rep.add("PASS", "PowerPoint built", f"{pptx} ({len(report)} slides"
            + (f", template {Path(args.template).name})" if args.template else ")"))
    missing = [str(r["slide"]) for r in report if r["role"] == "content" and not r["notes"]]
    rep.add("WARN" if missing else "PASS", "Speaker notes carried over", "no notes on slides " + ", ".join(missing))
    unfit = [str(r["slide"]) for r in report if not r["fits"]]
    rep.add("FAIL" if unfit else "PASS", "Content fits by estimate", "still too tall at the smallest scale: " + ", ".join(unfit))

    check_fonts(rep, report, args.min_pt)
    check_diagrams(rep, pptx, out / "diagrams", args.min_pt)
    if args.html or args.marp_png:
        marp(build_md, out, env, rep, args.html, args.marp_png)
    if args.no_render:
        rep.add("SKIP", "PowerPoint rendered", "--no-render")
    else:
        render_pptx(pptx, out, env, rep, report)
    rep.print()
    return 1 if rep.failed else 0


if __name__ == "__main__":
    sys.exit(main())
