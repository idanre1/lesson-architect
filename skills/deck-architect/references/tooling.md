# Tools: build, render and troubleshoot

## Install once (no sudo)

```
bash <skill-dir>/scripts/setup_tools.sh          # into ~/.cache/deck-architect (or $DECK_TOOLS)
```

It installs a portable Node (when no Linux Node 18+ is on PATH), Marp CLI, Mermaid CLI, and Chrome for Testing. It also fetches any shared libraries Chrome is missing (from apt packages, extracted without root) and an extracted LibreOffice AppImage, then writes `env.sh`. `build_deck.py` reads `env.sh` by itself.

The Python scripts need `python-pptx`, `pymupdf` and `pillow`; `check_deck.py` needs only the standard library. With uv:

```
uv run --no-project --with python-pptx --with pymupdf --with pillow python <skill-dir>/scripts/build_deck.py deck.md
```

## Commands

| Step | Command |
|---|---|
| Structural and voice check | `check_deck.py deck.md --blueprint deck.blueprint.md` |
| Build PowerPoint, render, check | `build_deck.py deck.md [--template corp.potx]` |
| Force a renderer | `build_deck.py deck.md --renderer powerpoint` (or `libreoffice`) |
| Also Marp HTML / Marp PNG clip check | `build_deck.py deck.md --html --marp-png` |
| Template layouts | `md2pptx.py --list-layouts corp.potx` |
| Converter only (no render) | `md2pptx.py deck.md -o deck.pptx [--template ...] [--report r.json]` |
| Source hash for the blueprint | `sha256sum source.md \| cut -c1-16` |

Outputs: `deck.pptx` beside the deck. Everything else goes in `deck.build/`: the build copy of the Markdown, `diagrams/`, `deck.pdf`, `pages/slide-NN.png`, `sheet-N.png` and `pptx-report.json`. With `--html` it also holds `deck.html`. Do not commit `deck.build/`.

## Rendering and fonts

`build_deck.py` renders the built `.pptx` to PDF and PNG to check it. It picks the renderer itself:

1. **Desktop PowerPoint**, on Windows or from WSL through `powershell.exe`. `scripts/pptx_render.ps1` opens a copy read-only and without a window, saves a PDF, and reports every shape's real size. It leaves your open presentations alone and quits PowerPoint only if it started it. With this render, "Tables as tall as estimated", "Text boxes as tall as estimated" and "Code inside its panel" compare PowerPoint's own layout with the estimate.
2. **LibreOffice**, when PowerPoint cannot be reached. The build adds the WARN "Rendered with LibreOffice", because LibreOffice breaks lines and spaces rows differently. Treat its overflow results as approximate and recheck in PowerPoint before you present.

`--renderer powerpoint` fails instead of falling back. `--renderer libreoffice` skips PowerPoint. Predicting the PowerPoint layout from a LibreOffice render is planned, not implemented; the measurements and design are in [powerpoint-prediction.md](powerpoint-prediction.md).

Text is measured with the theme font's own files, through Pillow. The build looks in the Windows font folders (also `/mnt/c/Windows/Fonts` on WSL), then asks `fc-match`. The row "Text measured with font files" says which file it used. A corporate font that only Windows has installed for your user is not visible from WSL. Copy its `.ttf` files to `~/.local/share/fonts/` and run `fc-cache`. Without a font file the converter falls back to an average glyph width, so sizes are less exact.

## Known traps

| Symptom | Cause | Fix |
|---|---|---|
| `npx` runs but tools fail oddly on WSL | PATH finds the Windows `node` under `/mnt/c` | `setup_tools.sh` installs a Linux Node and `env.sh` puts it first |
| Chrome exits with "error while loading shared libraries" | Missing `libnss3`, `libnspr4`, `libasound2`, … | Re-run `setup_tools.sh`; it extracts the missing packages into `$DECK_TOOLS/libs` |
| LibreOffice hangs or reports a profile lock | Another soffice is running with the same profile | `build_deck.py` uses its own `HOME` in `deck.build/lo-home`; close other soffice runs |
| Code lines wrap in the LibreOffice render | LibreOffice substitutes a wider font for Consolas | Render with PowerPoint; otherwise the converter sizes code for the substitute, so shorten lines when it still wraps |
| "Rendered with LibreOffice" on WSL | `powershell.exe` is not on PATH, or PowerPoint is not installed or licensed on the Windows side | Check `powershell.exe -NoProfile -Command '$PSVersionTable'` from WSL; the WARN gives the reason |
| An ASCII drawing shows as code text | Only `A --label--> B` chains and timelines are redrawn | `check_deck.py` warns "Text diagrams convert to shapes"; rewrite it as a mermaid flowchart |
| A DOM overflow check on Marp HTML passes everything | Marp's HTML shows one slide at a time | Check the PNG export (`--marp-png`) or the PowerPoint render, not the HTML DOM |
| Table words break mid-word in Marp | Narrow columns in `cols` layouts | Shorten cells, give the wide column more room with a CSS class in the deck's `style`, or split the slide |
| Text looks fine in PowerPoint, but the render check reports the footer band | The size estimate is slightly low for this font | Trust the render; trim the slide |
| Diagram missing in the PowerPoint | `md2pptx.py` was run directly on a deck with Mermaid blocks | Use `build_deck.py`; it renders Mermaid first |
| White text on pale table rows or code boxes | The template's content layout has a dark background and the table style uses its light text colour | The converter prefers a light-background content layout and sets table and code text colours itself; pick a light layout with `--layout-content` if the auto-pick is wrong (`md2pptx.py --list-layouts T.potx` shows each background) |
| Tables wrap more than planned and overlap the text below | The template's font is not installed and the render uses a wider one | `build_deck.py` warns "Theme font installed" and sizes text for the wider font; the "No overlapping text" check catches what is left |
| Diagram labels unreadable | A tall flowchart placed in half a slide | Full width, `flowchart LR`, short labels; the "Diagram labels" check gives the placed size |
