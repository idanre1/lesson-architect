#!/usr/bin/env python3
"""Structural and voice checker for deck-architect decks (Marp Markdown).

Checks slide structure, speaker notes, the slide budget, the blueprint's
must-not-say list, recipe rules (compare framing, board brevity), plain-voice lint, placeholders,
Mermaid blocks and source drift. It does NOT judge whether the deck moves
knowledge; see references/quality-review.md for the render, visual,
persona and correctness passes.

Usage:
  check_deck.py DECK.md [--blueprint DECK.blueprint.md] [--budget N]
                [--recipe briefing|compare|board] [--forbid FILE]

Exit code 0 when no check FAILs (warnings allowed), 1 otherwise, 2 on usage errors.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import native_blocks  # noqa: E402

DIRECTIVE_KEYS = (
    "class|paginate|header|footer|backgroundColor|backgroundImage|backgroundPosition|"
    "backgroundRepeat|backgroundSize|color|theme|size|headingDivider|style|math|lang|"
    "title|description|author|image|marp|transition"
)
DIRECTIVE_LINE = re.compile(rf"^\s*_?(?:{DIRECTIVE_KEYS})\s*:", re.I)
COMMENT_RE = re.compile(r"<!--(.*?)-->", re.S)
FENCE_RE = re.compile(r"^\s*(```+|~~~+)\s*([\w-]*)")
ASCII_ART = re.compile(r"-+>|<-+|→|[┌┐└┘│─├┤]|\+-{2,}\+")
MERMAID_TYPES = re.compile(
    r"^(flowchart|graph|sequenceDiagram|classDiagram|stateDiagram(-v2)?|erDiagram|gantt|"
    r"timeline|pie|mindmap|block-beta|packet-beta|journey|quadrantChart|gitGraph|xychart-beta)\b"
)
EMOJI_RE = re.compile("[\U0001F300-\U0001FAFF\u2700-\u27BF\u2600-\u26FF\u2B50\u2B06\u2B07\u2B05\u27A1]")
SYMBOL_RE = re.compile(r"[\u2190-\u21FF\u27F0-\u27FF\u2900-\u297F\u2605\u2606\u2022]|(?<![<\-])-{1,2}>|=>")
MARKETING_RE = re.compile(
    r"\b(seamless(ly)?|leverag(e|es|ed|ing)|unlock(s|ed|ing)?|game[- ]chang\w*|cutting[- ]edge|"
    r"best[- ]in[- ]class|world[- ]class|state[- ]of[- ]the[- ]art|revolutionar\w*|effortless(ly)?|"
    r"synerg\w+|supercharg\w*|empower\w*|robust(ness)?|powerful|blazing(ly)?|next[- ]gen(eration)?)\b",
    re.I,
)
ID_RE = re.compile(r"\b(?!(?:SHA|UTF|AES|DDR\d?|LPDDR\d?|ISO|RFC|CRC|PCIE|GEN|USB|IPV|HTTP|TLS|ARM|RV)-)[A-Z]{1,5}-\d{1,4}\b")
COMPARE_FAIL_RE = re.compile(
    r"\b(fork(s|ed|ing)?|clon(e|es|ed|ing)|copy[- ]?past(e|ed|ing)|copied (from|over)|not taken|"
    r"not reused|strip(ped|ping)? (out|down)|opt[- ](in|out))\b",
    re.I,
)
COMPARE_WARN_RE = re.compile(
    r"\b(adapt(s|ed|ing|ation)?|reus(e|es|ed|ing)|port(s|ed|ing)? (from|of|over)|we take|"
    r"cheap(er|ly)?|small change|just glue|effort)\b",
    re.I,
)
PLACEHOLDER_RE = re.compile(
    r"<(?!/?(?:div|p|br|span|b|i|em|strong|code|sup|sub|img|a|table|tr|td|th|ul|ol|li)\b)[A-Z…][^<>\n]{1,120}>"
)
PLACEHOLDER_WORDS_RE = re.compile(r"\b(TBD|TODO|lorem ipsum)\b|\{\{|\[insert", re.I)
HTML_TAG_RE = re.compile(r"</?([a-zA-Z][\w-]*)([^>]*)>")
ALLOWED_DIV = re.compile(r'^\s*(class="[\w\s-]*")?\s*$')
RECIPES = ("briefing", "compare", "board")
BULLET_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*\S)")
BOARD_MAX_SLIDES, BOARD_MAX_BULLETS, BOARD_MAX_WORDS, BOARD_MAX_TABLE = 6, 4, 8, (4, 3)
OPEN_POINTS_TITLE = re.compile(r"\b(open|decisions?|decide|questions?|next steps?|asks?)\b", re.I)


class Report:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str]] = []

    def check(self, ok: bool, name: str, detail: str = "", warn: bool = False) -> None:
        self.rows.append(("PASS" if ok else ("WARN" if warn else "FAIL"), name, "" if ok else detail))

    @property
    def failed(self) -> bool:
        return any(s == "FAIL" for s, _, _ in self.rows)

    def print(self) -> None:
        for status, name, detail in self.rows:
            print(f"[{status}] {name}" + (f" — {detail}" if detail else ""))
        c = Counter(s for s, _, _ in self.rows)
        print(f"\n{c['PASS']} passed, {c['WARN']} warnings, {c['FAIL']} failed.")
        print("Structural and voice checks only. They do not show that the deck moves knowledge;"
              " run the render, visual, persona and correctness passes.")


class Slide:
    def __init__(self, number: int, raw: str) -> None:
        self.number = number
        self.raw = raw
        self.classes: set[str] = set()
        self.paginate = True
        self.notes: list[str] = []
        body = raw
        for m in COMMENT_RE.finditer(raw):
            inner = m.group(1).strip()
            lines = [l for l in inner.splitlines() if l.strip()]
            if lines and all(DIRECTIVE_LINE.match(l) for l in lines):
                for l in lines:
                    k, _, v = l.strip().partition(":")
                    if k.strip().lstrip("_") == "class":
                        self.classes |= set(v.split())
                    if k.strip().lstrip("_") == "paginate" and v.strip() == "false":
                        self.paginate = False
            else:
                self.notes.append(inner)
        body = COMMENT_RE.sub("", body)
        self.body = body
        self.prose, self.code_blocks = split_code(body)
        self.titles = [l[2:].strip() for l in self.prose.splitlines() if l.startswith("# ")]
        self.title = self.titles[0] if self.titles else ""
        self.role = "content"

    @property
    def notes_text(self) -> str:
        return "\n".join(self.notes)

    @property
    def has_object(self) -> bool:
        if self.code_blocks or re.search(r"^\s*!\[", self.prose, re.M):
            return True
        return bool(re.search(r"^\s*\|.*\|\s*$", self.prose, re.M))

    def tables(self) -> list[list[list[str]]]:
        out, cur = [], []
        for line in self.prose.splitlines():
            if line.strip().startswith("|"):
                row = [c.strip() for c in line.strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{3,}:?", c) for c in row):
                    cur.append(row)
            elif cur:
                out.append(cur)
                cur = []
        if cur:
            out.append(cur)
        return out


def split_code(text: str) -> tuple[str, list[tuple[str, str]]]:
    prose, blocks, cur, lang, fence = [], [], None, "", ""
    for line in text.splitlines():
        m = FENCE_RE.match(line)
        if cur is None and m:
            cur, lang, fence = [], m.group(2), m.group(1)
            continue
        if cur is not None and line.strip().startswith(fence[:3]) and line.strip().strip(fence[0]) == "":
            blocks.append((lang, "\n".join(cur)))
            cur = None
            continue
        (cur if cur is not None else prose).append(line)
    if cur is not None:
        blocks.append((lang, "\n".join(cur)))
    return "\n".join(prose), blocks


def split_slides(text: str) -> tuple[str, list[str]]:
    m = re.match(r"\A---\s*\n(.*?)\n---\s*\n", text, re.S)
    front = m.group(1) if m else ""
    rest = text[m.end():] if m else text
    slides, cur, in_code = [], [], False
    for line in rest.splitlines():
        if FENCE_RE.match(line):
            in_code = not in_code
        if not in_code and line.strip() == "---":
            slides.append("\n".join(cur))
            cur = []
        else:
            cur.append(line)
    slides.append("\n".join(cur))
    return front, slides


def assign_roles(slides: list[Slide]) -> None:
    backup = False
    for i, s in enumerate(slides):
        if backup:
            s.role = "backup" if "divider" not in s.classes else "divider"
            continue
        if "divider" in s.classes and "backup" in s.classes or (
            s.title.strip().lower() == "backup" and (not s.paginate or "divider" in s.classes)
        ):
            s.role, backup = "backup-divider", True
        elif "lead" in s.classes or (i == 0 and not s.paginate):
            s.role = "lead"
        elif "divider" in s.classes:
            s.role = "divider"


def term_regex(item: str) -> re.Pattern | None:
    if len(item) > 2 and item.startswith("/") and item.endswith("/"):
        try:
            return re.compile(item[1:-1])
        except re.error:
            return None
    pre = r"\b" if re.match(r"\w", item) else ""
    post = r"\b" if re.search(r"\w$", item) else ""
    return re.compile(pre + re.escape(item) + post, re.I)


def parse_blueprint(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    info: dict = {"text": text, "sources": [], "forbid": [], "titles": [], "bullets": {}}
    for m in re.finditer(r"^Source:\s*(\S+)(?:.*?sha256=([0-9a-f]+))?", text, re.M | re.I):
        info["sources"].append((m.group(1), m.group(2)))
    m = re.search(r"^Recipe:\s*(\w+)", text, re.M | re.I)
    info["recipe"] = m.group(1).lower() if m else None
    m = re.search(r"^Slide budget:\s*(\d+)", text, re.M | re.I)
    info["budget"] = int(m.group(1)) if m else None
    sec = re.search(r"^## Must not say\s*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    if sec:
        for line in sec.group(1).splitlines():
            lm = re.match(r"^\s*[-*]\s+(.+?)\s*$", line)
            if lm:
                item = re.split(r"\s+--\s+", lm.group(1), maxsplit=1)[0].strip().strip("`")
                if item and not item.startswith("<"):
                    info["forbid"].append(item)
    sec = re.search(r"^## Exceptions\s*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    if sec:
        for n, k in re.findall(r"^\s*[-*]\s+Slide\s+(\d+):\s*up to\s+(\d+)\s+bullets", sec.group(1), re.M | re.I):
            info["bullets"][int(n)] = int(k)
    sec = re.search(r"^## Slides\s*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    if sec:
        main = re.split(r"^###\s+Backup", sec.group(1), flags=re.M)[0]
        info["titles"] = [t.rstrip(".") for t in re.findall(r"^\s*\d+\.\s+\*\*(.+?)\*\*", main, re.M)]
    return info


def norm(t: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", t.lower())) - {"the", "a", "an", "and", "of", "to", "in", "for", "on"}


def similar(a: str, b: str) -> bool:
    x, y = norm(a), norm(b)
    if not x or not y:
        return False
    return len(x & y) / len(x | y) >= 0.5 or x <= y or y <= x


def hits(regex: re.Pattern, slides: list[Slide], notes: bool = True, prose_only: bool = False) -> list[str]:
    found = []
    for s in slides:
        texts = [s.prose] if prose_only else [s.prose] + [c for _, c in s.code_blocks if not prose_only]
        if notes:
            texts.append(s.notes_text)
        for t in texts:
            for m in regex.finditer(t):
                found.append(f"slide {s.number}: '{m.group(0)}'")
    return found


def brief(items: list[str], n: int = 6) -> str:
    return "; ".join(items[:n]) + (f"; … ({len(items)} total)" if len(items) > n else "")


def words(text: str) -> int:
    return len(re.findall(r"[\w'./+-]+", re.sub(r"[*_`]", "", text)))


def board_checks(rep: Report, slides: list[Slide], backup: list[Slide], allowed: dict[int, int]) -> None:
    """The board recipe: few slides, few short bullets, small tables (references/board.md)."""
    rep.check(len(slides) <= BOARD_MAX_SLIDES, "Board: at most 6 slides",
              f"{len(slides)} slides including title and backup")
    many, long_b, prose, big = [], [], [], []
    for s in slides:
        lines = [l for l in s.prose.splitlines() if l.strip() and not l.lstrip().startswith(("#", "|", "<"))]
        bullets = [m.group(1) for l in lines if (m := BULLET_RE.match(l))]
        if len(bullets) > allowed.get(s.number, BOARD_MAX_BULLETS):
            many.append(f"slide {s.number}: {len(bullets)} bullets")
        long_b += [f"slide {s.number}: '{b[:40]}' ({words(b)} words)" for b in bullets if words(b) > BOARD_MAX_WORDS]
        prose += [f"slide {s.number}: '{l.strip()[:40]}'" for l in lines
                  if not BULLET_RE.match(l) and words(l) > 12 and s.role != "lead"]
        for t in s.tables():
            if len(t) - 1 > BOARD_MAX_TABLE[0] or max(len(r) for r in t) > BOARD_MAX_TABLE[1]:
                big.append(f"slide {s.number}: {len(t) - 1} rows x {max(len(r) for r in t)} cols")
    rep.check(not many, "Board: few bullets", f"more than {BOARD_MAX_BULLETS} on a slide: " + brief(many))
    rep.check(not long_b, "Board: short bullets", f"over {BOARD_MAX_WORDS} words: " + brief(long_b))
    rep.check(not big, "Board: small tables", "over 4 rows or 3 columns: " + brief(big))
    rep.check(not prose, "Board: no paragraphs", "prose lines over 12 words: " + brief(prose), warn=True)
    rep.check(not backup, "Board: no backup", f"{len(backup)} backup slides; move depth to the notes", warn=True)


def check(deck: Path, args) -> Report:
    rep = Report()
    text = deck.read_text(encoding="utf-8")
    front, raws = split_slides(text)
    slides = [Slide(i + 1, r) for i, r in enumerate(raws)]
    assign_roles(slides)
    bp = parse_blueprint(Path(args.blueprint)) if args.blueprint else None
    recipe = args.recipe or (bp and bp["recipe"]) or "briefing"
    budget = args.budget or (bp and bp["budget"])
    forbid = list(bp["forbid"]) if bp else []
    if args.forbid:
        forbid += [l.strip()[2:].split(" -- ")[0].strip() if l.strip().startswith("- ") else l.strip()
                   for l in Path(args.forbid).read_text(encoding="utf-8").splitlines() if l.strip()]

    main = [s for s in slides if s.role in ("lead", "content")]
    content = [s for s in slides if s.role == "content"]
    backup = [s for s in slides if s.role == "backup"]

    rep.check(re.search(r"^marp:\s*true\s*$", front, re.M) is not None, "Marp front matter",
              "front matter must contain 'marp: true'")
    bad_titles = [str(s.number) for s in slides if len(s.titles) != 1]
    rep.check(not bad_titles, "One title per slide", "slides without exactly one '# ' title: " + ", ".join(bad_titles))
    rep.check(bool(slides) and slides[0].role == "lead", "Title slide first",
              "first slide should carry '<!-- _class: lead -->'", warn=True)

    no_notes = [str(s.number) for s in content if len(s.notes_text.split()) < 8]
    rep.check(not no_notes, "Notes on main slides", "main slides with no or very short speaker notes: " + ", ".join(no_notes))

    if budget:
        rep.check(len(main) <= budget, "Slide budget", f"{len(main)} main slides, budget {budget}")
    else:
        rep.check(False, "Slide budget", "no budget given (blueprint 'Slide budget:' or --budget)", warn=True)
    rep.check(len(backup) <= max(4, len(main) // 3), "Backup kept short",
              f"{len(backup)} backup slides for {len(main)} main slides", warn=True)

    if bp and bp["titles"]:
        deck_titles = [s.title for s in main]
        missing = [t for t in bp["titles"] if not any(similar(t, d) for d in deck_titles)
                   and not t.lower().startswith("title")]
        extra = [d for d in deck_titles[1:] if not any(similar(t, d) for t in bp["titles"])]
        ok = len(bp["titles"]) == len(main) and not missing and not extra
        detail = f"blueprint {len(bp['titles'])} main slides, deck {len(main)}"
        if missing:
            detail += "; not in deck: " + brief(missing, 4)
        if extra:
            detail += "; not in blueprint: " + brief(extra, 4)
        rep.check(ok, "Blueprint slides match deck", detail, warn=True)

    if forbid:
        found = []
        for item in forbid:
            rx = term_regex(item)
            if rx is None:
                found.append(f"bad regex {item}")
                continue
            found += hits(rx, slides)
        rep.check(not found, "Must not say", brief(found))
    else:
        rep.check(False, "Must not say", "no must-not-say list (blueprint '## Must not say')", warn=True)

    if recipe not in RECIPES:
        rep.check(False, "Known recipe", f"'{recipe}' is not one of {', '.join(RECIPES)}")
    if recipe == "compare":
        rep.check(not (f := hits(COMPARE_FAIL_RE, slides)), "Target-first framing",
                  "derivation or opt-in/opt-out wording: " + brief(f))
        rep.check(not (f := hits(COMPARE_WARN_RE, slides, prose_only=True)), "Target-first wording",
                  "check these read as the target's own design, not edits to the base: " + brief(f), warn=True)

    rep.check(not (f := hits(EMOJI_RE, slides)), "Voice: no emoji", brief(f))
    rep.check(not (f := hits(SYMBOL_RE, slides, prose_only=True)), "Voice: no decorative symbols",
              "arrows/bullets/stars outside code and diagrams: " + brief(f), warn=True)
    rep.check(not (f := hits(MARKETING_RE, slides)), "Voice: no marketing words", brief(f), warn=True)
    rep.check(not (f := hits(re.compile(r"(?<![!\[])!(?=\s|$)(?!\[)"), slides, prose_only=True)),
              "Voice: no exclamation marks", brief(f), warn=True)
    chains = [f"slide {s.number}" for s in slides for l in s.prose.splitlines() if len(re.findall(r"\*\*[^*]+\*\*", l)) >= 3]
    rep.check(not chains, "Voice: no bold chains", brief(chains), warn=True)
    rep.check(not (f := hits(ID_RE, slides, prose_only=True)), "Voice: no internal IDs",
              "ID-like tokens (add real ones to the must-not-say list): " + brief(f), warn=True)

    ph = hits(PLACEHOLDER_RE, slides, notes=True, prose_only=True) + hits(PLACEHOLDER_WORDS_RE, slides)
    rep.check(not ph, "No unfilled placeholders", brief(ph))

    unknown = []
    for s in slides:
        for m in HTML_TAG_RE.finditer(s.prose):
            tag, attrs = m.group(1).lower(), m.group(2)
            if tag == "div" and (m.group(0).startswith("</") or ALLOWED_DIV.match(attrs)):
                continue
            if tag == "p" and (m.group(0).startswith("</") or 'class="note"' in attrs):
                continue
            if tag in ("br",):
                continue
            unknown.append(f"slide {s.number}: {m.group(0)[:30]}")
    rep.check(not unknown, "Known HTML only", "the PowerPoint converter ignores: " + brief(unknown), warn=True)

    bad_mmd = [f"slide {s.number}" for s in slides for lang, c in s.code_blocks
               if lang == "mermaid" and not MERMAID_TYPES.match(c.strip())]
    rep.check(not bad_mmd, "Mermaid blocks valid", "unknown diagram type in " + brief(bad_mmd))

    drawn = [f"slide {s.number}" for s in slides for lang, c in s.code_blocks
             if lang in native_blocks.TEXT_LANGS and ASCII_ART.search(c)
             and not native_blocks.code_block_native(lang, c.splitlines())]
    rep.check(not drawn, "Text diagrams convert to shapes",
              "drawn with characters, so PowerPoint shows them as code text; use a mermaid flowchart, "
              "an `A --label--> B` chain or `t0 event` lines: " + brief(drawn), warn=True)

    big = []
    for s in content:
        for t in s.tables():
            rows, cols = len(t) - 1, max(len(r) for r in t)
            if rows > 10 or cols > 6:
                big.append(f"slide {s.number}: {rows} rows x {cols} cols")
    rep.check(not big, "Tables fit a room", brief(big), warn=True)

    if recipe == "board":
        board_checks(rep, slides, backup, bp["bullets"] if bp else {})
    claims = [str(s.number) for s in content if not s.has_object and not OPEN_POINTS_TITLE.search(s.title)]
    rep.check(recipe == "board" or not claims, "Main slides carry a table, format, diagram or code",
              "slides that may only claim (move to notes, back them with a table, or cut): " + ", ".join(claims), warn=True)
    rep.check(any(OPEN_POINTS_TITLE.search(s.title) for s in content), "Open points or decisions slide",
              "no main slide about open points, decisions or next steps", warn=True)

    if bp:
        if not bp["sources"]:
            rep.check(False, "Source unchanged", "blueprint has no 'Source:' line", warn=True)
        for src, digest in bp["sources"]:
            p = (Path(args.blueprint).parent / src)
            if not digest:
                rep.check(False, f"Source unchanged ({src})", "no sha256= recorded", warn=True)
            elif not p.exists():
                rep.check(False, f"Source unchanged ({src})", "source file not found", warn=True)
            else:
                now = hashlib.sha256(p.read_bytes()).hexdigest()
                rep.check(now.startswith(digest.lower()), f"Source unchanged ({src})",
                          f"source changed since the blueprint (now sha256={now[:16]}); re-plan affected slides")
    return rep


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("deck")
    ap.add_argument("--blueprint")
    ap.add_argument("--budget", type=int)
    ap.add_argument("--recipe", choices=RECIPES)
    ap.add_argument("--forbid", help="extra must-not-say list, one item per line")
    args = ap.parse_args(argv)
    deck = Path(args.deck)
    if not deck.exists() or (args.blueprint and not Path(args.blueprint).exists()):
        print("file not found", file=sys.stderr)
        return 2
    rep = check(deck, args)
    rep.print()
    return 1 if rep.failed else 0


if __name__ == "__main__":
    sys.exit(main())
