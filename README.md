# lesson-architect

A Copilot CLI agent skill that writes **student-facing lessons that are deliberately taught**, as Markdown documents or executable Jupyter notebooks, for mathematics, research papers, piano practice, and unfamiliar technical topics.

It replaces "detailed but disconnected" output with a fixed workflow:

**brief → blueprint → draft → structural check → continuity audit → correctness audit → revision**

- The **blueprint** (central question, observable outcomes, prerequisite order, a purpose for each section, outcome→exercise alignment, misconceptions) is written *before* drafting and saved beside the lesson.
- The **continuity audit** (can the stated learner follow it without filling gaps?) and the **correctness audit** (are claims, numbers, and code right?) are separate passes.
- An automated **structural checker** verifies required parts, ordering, and outcome coverage, and says every time that passing it does not prove teaching quality.

Two modes: **Author** (default; one complete lesson file, no interview) and **Tutor** (only when asked; interactive, diagnostic, evidence-based).

The repository also holds a sibling skill, **deck-architect**, for technical presentations to expert engineers (see [deck-architect](#deck-architect) below).

## Layout

```text
skills/lesson-architect/          ← the skill (this folder is what gets installed)
├── SKILL.md                      ← triggers + workflow (compact)
├── references/
│   ├── pedagogy.md               ← how to teach in an authored lesson
│   ├── subject-adaptations.md    ← papers, math, piano, technical, notebooks
│   ├── companion-canvas.md       ← companion page (*.companion.html) authoring rules
│   ├── quality-review.md         ← structural/continuity/correctness audits, marker spec
│   └── tutor-mode.md             ← interactive mode
├── assets/
│   ├── blueprint-template.md
│   ├── lesson-template.md
│   └── notebook-template.ipynb   ← genuine nbformat-4 notebook
└── scripts/check_lesson.py       ← structural checker (stdlib; optional nbformat/nbclient)
skills/deck-architect/            ← sibling skill: technical decks (Marp + PowerPoint)
├── SKILL.md
├── references/                   ← briefing, compare, board, slides, voice, quality-review, tooling
├── assets/                       ← deck blueprint template, Marp deck template
└── scripts/
    ├── check_deck.py             ← structure, voice, must-not-say, drift (stdlib)
    ├── md2pptx.py                ← Marp Markdown to editable PowerPoint (python-pptx), optional .potx
    ├── native_blocks.py          ← flowcharts, ASCII chains and timelines that become native shapes or tables
    ├── build_deck.py             ← Mermaid render, PowerPoint, render checks (desktop PowerPoint, else LibreOffice), contact sheets
    ├── pptx_render.ps1           ← desktop PowerPoint render and shape measurement (Windows, or WSL through powershell.exe)
    └── setup_tools.sh            ← installs node, Marp, Mermaid, Chrome, LibreOffice without sudo
extensions/lesson-companion/      ← Lesson Companion canvas (Copilot extension, see its README)
examples/                         ← four sample lessons and one sample deck, each with blueprint + review
evals/                            ← evaluation cases, defective fixtures (lessons and decks), runner
PROVENANCE.md                     ← sources inspected, ideas borrowed, licensing decisions
```

## Install (Copilot CLI, personal skill)

Verified against GitHub's docs ([Adding agent skills for GitHub Copilot CLI](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-skills)) and Copilot CLI 1.0.81-11. Personal skills live in `~/.copilot/skills/<name>/`.

```bash
git clone https://github.com/idanre1/lesson-architect.git
cd lesson-architect
test -e ~/.copilot/skills/lesson-architect && echo "already exists; not overwriting" \
  || { mkdir -p ~/.copilot/skills && cp -r skills/lesson-architect ~/.copilot/skills/; }
copilot skill list | grep lesson-architect     # confirm discovery
```

In a running CLI session, use `/skills reload`, then `/skills info lesson-architect`.

**To update** after pulling changes: `rm -rf ~/.copilot/skills/lesson-architect && cp -r skills/lesson-architect ~/.copilot/skills/`.

Caveats:

- Do **not** use `copilot skill add skills/lesson-architect/SKILL.md`: for a file source the CLI copies only `SKILL.md`, dropping `references/`, `assets/`, and `scripts/`.
- `copilot skill add /path/to/lesson-architect/skills` (a *directory of skills*) also works and picks up edits live, but it writes the path into your Copilot settings.
- For a project-only install, copy the folder to `.github/skills/lesson-architect/` in that repository.

### Optional: notebook execution

The checker needs only Python 3.9+. To execute notebooks (`--execute`), use an environment with `nbformat`, `nbclient`, and `ipykernel`, for example:

```bash
uv venv ~/.venvs/lesson-architect && VIRTUAL_ENV=~/.venvs/lesson-architect uv pip install nbformat nbclient ipykernel
```

## Install the Lesson Companion canvas (optional)

The **Lesson Companion** canvas opens a lesson's `<lesson>.companion.html` (sliders and SVG charts) in a canvas panel and saves the learner's settings. See [extensions/lesson-companion/README.md](extensions/lesson-companion/README.md) for details. It installs as a user-scope Copilot extension, separately from the skill, so nothing loads twice:

```bash
mkdir -p ~/.copilot/extensions
ln -s "$PWD/extensions/lesson-companion" ~/.copilot/extensions/lesson-companion
```

Then reload extensions in a running session (the agent's `extensions_reload`). A symlink picks up edits live; copy the folder instead if you do not keep the clone. The extension starts only when the canvas is first opened.

## Notebook lessons: the default stack

A notebook lesson ships **executed** (stored outputs back every number in the prose), draws its figures with Plotly, adds ipywidgets sliders through a display-handle helper (never `widgets.interact`, which stalls `nbconvert`), and comes with a companion page `<lesson>.companion.html` for the Lesson Companion canvas. Each piece degrades cleanly when unavailable. See `references/subject-adaptations.md` ("When to use a notebook") and `references/companion-canvas.md`.

## Use

Copilot loads the skill automatically when a request matches its description, or explicitly with `/lesson-architect`:

```text
Use /lesson-architect to write a beginner Markdown lesson on solving two-step linear equations. I remember arithmetic but never understood algebra.

/lesson-architect Create a Jupyter notebook lesson on why 0.1 + 0.2 != 0.3 in Python. I know basic Python but not how numbers are stored.

/lesson-architect Teach me arXiv:1512.03385 (ResNet) as a Markdown lesson. I know layers, losses, and gradient descent, but not CNNs.

/lesson-architect A beginner piano practice lesson: I have a keyboard and want to play my first right-hand melody steadily.

/lesson-architect Tutor me interactively on eigenvectors. Ask me questions; don't write a file.
```

Each authored lesson is delivered with `<name>.blueprint.md` and a note stating assumptions, what was verified, and anything not executed.

### Repository-local auxiliary recipes

Keep specialized teaching recipes in the consuming repository, not in this
public skill. Add `.github/lesson-recipes/README.md` with a
`Recipe | Use when | File` table linking to recipe files relative to that index.
Each recipe states its scope, teaching sequence, and acceptance checks.

Lesson Architect reads the index before planning and loads only recipes matching
the task. You can also explicitly select a recipe file. Without a matching recipe,
the normal workflow is unchanged. This works in author and tutor modes; selected
recipes are recorded in the blueprint or tutor working notes and checked during
the audits. Recipes provide guidance, not permission to run commands or override
higher-priority instructions.

This is a Markdown convention, not a plugin system. No loader or dependencies
are required, and the structural checker does not automatically verify recipe
compliance.

Run the checker yourself:

```bash
python3 ~/.copilot/skills/lesson-architect/scripts/check_lesson.py lesson.md --blueprint lesson.blueprint.md
python3 ~/.copilot/skills/lesson-architect/scripts/check_lesson.py paper-lesson.md --kind paper
~/.venvs/lesson-architect/bin/python ~/.copilot/skills/lesson-architect/scripts/check_lesson.py lesson.ipynb --execute
```

## Evaluation

```bash
~/.venvs/lesson-architect/bin/python evals/run_evals.py   # plain python3 also works but skips notebook execution
```

- **Part A (automated, structural):** the four sample lessons must pass the checker (the notebook is executed in a clean kernel), and six defective fixtures (encyclopedic summary, misaligned practice, paper without claim separation, unfilled template, Markdown renamed `.ipynb`, crashing notebook) must be rejected for the expected reasons.
- **Part B (qualitative, recorded):** each sample has a `review.md` with continuity and correctness verdicts and evidence. The runner only checks that verdicts were recorded; the judgments themselves are human/agent review.

| Sample | Format | Folder |
|---|---|---|
| Two-step linear equations (beginner math) | Markdown | [examples/math-two-step-equations](examples/math-two-step-equations) |
| Floating-point numbers in Python (technical) | Jupyter | [examples/floating-point-notebook](examples/floating-point-notebook) |
| *Deep Residual Learning for Image Recognition* (paper) | Markdown | [examples/paper-resnet](examples/paper-resnet) |
| First right-hand melody (beginner piano) | Markdown | [examples/piano-first-melody](examples/piano-first-melody) |

## deck-architect

Builds technical presentations from one of three recipes: **briefing** (experts meet a design they don't know), **compare** (a new design shown table by table against an existing one, ideally from a fit-gap or mapping document), and **board** (a proposal to leadership in at most 6 slides of short bullets). The deck source is Marp Markdown with speaker notes; the PowerPoint is regenerated from it, optionally in a corporate `.potx` template.

Workflow: **brief → blueprint → review 1 → first draft → review 2 → qualification passes → delivery**. The skill stops for the user after the blueprint and again after the first draft. The qualification passes (structural and voice check, render checks, a visual subagent, persona subagents, a correctness audit) run only on the approved draft. Every user correction becomes a rule in the blueprint (`## Must not say`, `## How the deck should read`), which the checker enforces.

Install it like lesson-architect, or link it so edits apply live:

```bash
cp -r skills/deck-architect ~/.copilot/skills/        # or: ln -s "$PWD/skills/deck-architect" ~/.copilot/skills/deck-architect
bash ~/.copilot/skills/deck-architect/scripts/setup_tools.sh   # optional: Marp, Mermaid, Chrome, LibreOffice into ~/.cache/deck-architect
```

`check_deck.py` needs only Python. `md2pptx.py` and `build_deck.py` need `python-pptx`, `pymupdf` and `pillow` (for example `uv run --with python-pptx --with pymupdf --with pillow python ...`). Without the toolchain, `build_deck.py --no-render` still builds and checks the PowerPoint. When desktop PowerPoint is reachable (Windows, or WSL with `powershell.exe`), the render checks use it; otherwise they use LibreOffice and warn that line breaks may differ.

```text
/deck-architect A 20-minute design review of our new compaction scheduler for the storage team. Source: docs/compaction.md. PowerPoint with templates/corp.potx.

/deck-architect Present the v2 DMA engine to the driver team through the features of the v1 engine they know. The fit-gap is docs/dma-fitgap.md.

/deck-architect A board deck, at most 6 slides, proposing how we build the v2 DMA engine. Don't name the v1 engine.
```

```bash
python3 ~/.copilot/skills/deck-architect/scripts/check_deck.py deck.md --blueprint deck.blueprint.md
uv run --with python-pptx --with pymupdf --with pillow python ~/.copilot/skills/deck-architect/scripts/build_deck.py deck.md --template corp.potx --html
```

| Sample | Recipe | Folder |
|---|---|---|
| Quota service v2, built on a token-bucket library (synthetic) | compare | [examples/deck-quota-v2](examples/deck-quota-v2) |

The evaluation runner's **Part C** runs `check_deck.py` on the sample deck and on ten defective deck fixtures (marketing and claim-only slides, leaked names and IDs, derivation framing, an over-long board deck, missing notes and over budget, unfilled template, broken Mermaid, stale source, text below 12 pt, box art that stays code text), checks that a short board deck passes (and one with a per-slide bullet exception), builds a fixture whose ASCII chain and timeline must become native objects, builds the sample when `python-pptx` is available, and confirms the sample's `review.md` records a verdict for every deck check. `evals/cases.json` also lists trigger prompts and the correction-replay procedure, which are run by hand.

## Limitations

- Structural checks cannot judge clarity, motivation, or fairness of exercises; those rest on the audits in `references/quality-review.md`, done by the same model that wrote the lesson unless you review them yourself.
- The sample lessons were produced by agents following the skill and then reviewed and revised; they have not been tested with real learners.
- The checker does not verify facts: paper quotes and numbers, calculations, and melodies are checked in the correctness audit, not automatically. In all four samples the first draft passed the checker while the audits still found real errors.
- Tutor mode is specified but not covered by automated evaluation.
- Piano lessons describe notes in letter names and rhythm values; the skill does not generate staff notation images.
- deck-architect: the PowerPoint converter supports a Markdown subset (`references/slides.md`), estimates text size from average glyph widths, and renders with substitute fonts when the template's fonts are not installed; the render checks catch overflow and overlap, not every typographic difference from PowerPoint. Persona and visual reviews are agent judgments.

## Provenance and license

See [PROVENANCE.md](PROVENANCE.md). Apache-2.0 (see [LICENSE](LICENSE)).
