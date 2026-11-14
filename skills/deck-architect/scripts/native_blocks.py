"""Native-block parsing shared by md2pptx.py and check_deck.py (standard library only).

Code blocks the PowerPoint converter redraws as editable objects instead of text:
- Mermaid flowcharts (no subgraphs, at most MAX_NODES nodes and MAX_LAYERS layers) -> boxes and connectors;
- an ASCII chain `A --label--> B --> C`, optionally with a second line of descriptions
  that start under their node -> a left-to-right row of boxes;
- three or more lines starting with a time (`t0`, `5 ms`, `12:30`) -> a Time | Event table.
"""
from __future__ import annotations

import re

FLOW_HEAD = re.compile(r"^\s*(?:flowchart|graph)\s+(LR|RL|TD|TB|BT)\s*;?\s*$")
FLOW_SKIP = re.compile(r"^\s*(?:%%|classDef\b|linkStyle\b|click\b|direction\b|accTitle|accDescr)")
FLOW_MARK = re.compile(r"^\s*(?:style|class)\s+([\w,\s-]+?)(?:\s+\S*)?\s*;?\s*$")
NODE_RE = re.compile(r"\s*([A-Za-z_][\w-]*)(?:(\[\[|\[\(|\(\[|\(\(|\[/|\[\\|\{\{|\[|\(|\{|>)(.*?)"
                     r"(\]\]|\)\]|\]\)|\)\)|/\]|\\\]|\}\}|\]|\)|\}))?(?::::(\w+))?\s*")
EDGE_RE = re.compile(r"\s*(<?)(-{2,}>|-{3,}|={2,}>|={3,}|-\.+->|-\.+-|--[ox])(?:\|([^|]*)\|)?\s*"
                     r"|\s*(--|==|-\.)\s+([^|>]+?)\s+(-{2,}>|-{3,}|={2,}>|={3,}|\.+->|\.+-)\s*")
SHAPES = {"{": "diamond", "{{": "diamond", "((": "round", "([": "round", "(": "round"}
MAX_NODES, MAX_LAYERS = 16, 7


def clean_label(s):
    s = s.strip().strip('"').strip()
    s = re.sub(r"<br\s*/?>", "<br>", s)
    return re.sub(r"</?(?!br>)[a-z][^>]*>", "", s)


def parse_flowchart(code: str):
    """Mermaid flowchart subset -> diagram block, or None (subgraphs, unusual syntax, too large)."""
    lines = [l for l in code.splitlines() if l.strip()]
    if not lines or not FLOW_HEAD.match(lines[0]):
        return None
    d = FLOW_HEAD.match(lines[0]).group(1)
    nodes, order, edges, marked = {}, [], [], set()

    def node(m):
        nid, op, label, _, cls = m.groups()
        if nid not in nodes:
            nodes[nid] = {"id": nid, "label": nid, "shape": "rect", "sub": "", "accent": False}
            order.append(nid)
        if op:
            nodes[nid]["label"] = clean_label(label) or nid
            nodes[nid]["shape"] = SHAPES.get(op, "rect")
        if cls:
            marked.add(nid)
        return nid

    for raw in lines[1:]:
        for stmt in raw.split(";"):
            if not stmt.strip() or FLOW_SKIP.match(stmt):
                continue
            if re.match(r"\s*(subgraph|end)\b", stmt):
                return None
            mk = FLOW_MARK.match(stmt)
            if mk:
                marked.update(x.strip() for x in mk.group(1).split(","))
                continue
            pos, prev, pending = 0, None, None
            while pos < len(stmt):
                group = []
                while True:
                    m = NODE_RE.match(stmt, pos)
                    if not m or m.end() == pos:
                        return None
                    group.append(node(m))
                    pos = m.end()
                    if stmt.startswith("&", pos):
                        pos += 1
                        continue
                    break
                if prev is not None:
                    for a in prev:
                        for b in group:
                            edges.append({"a": a, "b": b, **pending})
                if pos >= len(stmt):
                    break
                e = EDGE_RE.match(stmt, pos)
                if not e or e.end() == pos:
                    return None
                op = e.group(2) or e.group(6)
                pending = {"label": clean_label(e.group(3) or e.group(5) or ""), "arrow": op.endswith(">"),
                           "dashed": "." in op, "thick": "=" in op}
                prev, pos = group, e.end()
    if not nodes or len(nodes) > MAX_NODES:
        return None
    for nid in marked & nodes.keys():
        nodes[nid]["accent"] = True
    flip = d in ("RL", "BT")
    if flip:
        edges = [dict(e, a=e["b"], b=e["a"]) for e in edges]
    blk = {"t": "diagram", "dir": "LR" if d in ("LR", "RL") else "TD", "nodes": [nodes[k] for k in order],
           "edges": edges, "src": code}
    if max(rank_nodes(blk).values(), default=0) + 1 > MAX_LAYERS:
        return None
    return blk


CHAIN_ARROW = re.compile(r"\s+(?:-+(?:\s*([^\s<>-](?:[^<>]*?[^\s<>-])?)\s*-+)?>|→)\s+")
TIME_RE = re.compile(r"^\s*((?:[tT][+-]?\d+\w*)|\d+(?:\.\d+)?\s?(?:ns|us|µs|ms|s|min|h)|\d{1,2}:\d{2}(?::\d{2})?)"
                     r"\s*[:|]?\s+(\S.*)$")


def parse_chain(code_lines):
    """`A --label--> B --> C` (one line) plus an optional line of descriptions aligned under the nodes."""
    lines = [l.rstrip() for l in code_lines if l.strip()]
    if not 1 <= len(lines) <= 2 or (len(lines) == 2 and CHAIN_ARROW.search(lines[1])):
        return None
    head = lines[0]
    arrows = list(CHAIN_ARROW.finditer(head))
    if not arrows:
        return None
    spans, start = [], len(head) - len(head.lstrip())
    for a in arrows:
        spans.append((start, a.start()))
        start = a.end()
    spans.append((start, len(head)))
    names = [head[s:e].strip() for s, e in spans]
    if any(not n or re.search(r"[;{}=]|\w\(", n) for n in names):
        return None
    nodes = [{"id": f"n{k}", "label": re.sub(r"^[\[(](.*)[\])]$", r"\1", n), "shape": "rect", "sub": "",
              "accent": k == len(names) - 1} for k, n in enumerate(names)]
    if len(lines) == 2:
        starts = [s + len(head[s:e]) - len(head[s:e].lstrip()) for s, e in spans]
        for m in re.finditer(r"\S+(?: \S+)*", lines[1]):     # a description starts under its node
            k = min(range(len(starts)), key=lambda c: abs(starts[c] - m.start()))
            nodes[k]["sub"] = (nodes[k]["sub"] + " " + m.group()).strip()
    edges = [{"a": f"n{k}", "b": f"n{k + 1}", "label": (a.group(1) or "").strip(), "arrow": True,
              "dashed": False, "thick": False} for k, a in enumerate(arrows)]
    return {"t": "diagram", "dir": "LR", "nodes": nodes, "edges": edges, "src": "\n".join(code_lines)}


def parse_timeline(code_lines):
    lines = [l for l in code_lines if l.strip()]
    ms = [TIME_RE.match(l) for l in lines]
    if len(lines) < 3 or not all(ms):
        return None
    return {"t": "table", "rows": [["Time", "Event"]] + [[m.group(1), re.sub(r"\s{2,}", " ", m.group(2).strip())] for m in ms],
            "src": "\n".join(code_lines)}


TEXT_LANGS = ("", "text", "txt", "plain", "plaintext")


def code_block_native(lang, code_lines):
    """The native block for a fenced code block, tagged with its "kind", or None to keep it as code."""
    found = None
    if lang == "mermaid":
        found = ("flowchart", parse_flowchart("\n".join(code_lines)))
    elif lang in TEXT_LANGS:
        found = ("timeline", parse_timeline(code_lines)) if parse_timeline(code_lines) else ("chain", parse_chain(code_lines))
    if not found or not found[1]:
        return None
    found[1]["kind"] = found[0]
    return found[1]


def rank_nodes(b):
    """Longest-path layer per node; back edges (cycles) are ignored."""
    succ = {n["id"]: [] for n in b["nodes"]}
    for e in b["edges"]:
        succ[e["a"]].append(e["b"])
    state, order = {}, []

    def visit(v):
        state[v] = 1
        for w in succ[v]:
            if state.get(w) is None:
                visit(w)
        state[v] = 2
        order.append(v)

    for n in b["nodes"]:
        if n["id"] not in state:
            visit(n["id"])
    pos = {v: i for i, v in enumerate(reversed(order))}
    rank = {n["id"]: 0 for n in b["nodes"]}
    for v in reversed(order):
        for w in succ[v]:
            if pos[w] > pos[v]:
                rank[w] = max(rank[w], rank[v] + 1)
    return rank
