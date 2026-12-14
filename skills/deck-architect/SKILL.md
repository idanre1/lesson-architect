---
name: deck-architect
description: Plans and builds technical presentations for engineering audiences and their leadership, as Marp Markdown decks with speaker notes and editable PowerPoint (optionally in a corporate .potx template). Four recipes: briefing (a design the room doesn't know), compare (a new design table by table against an existing one, from a fit-gap or mapping document if given), board (a proposal to leadership in at most 6 slides of short bullets), and memo (a one- or two-page architecture memo for one module, in a Word memo template). Works in two user reviews (blueprint, then a first draft), and only after the draft is approved checks the deck structurally, renders it, and reviews it visually and through audience personas. Use when the user asks for slides, a deck, a presentation, a PowerPoint, a design-review or knowledge-transfer talk for engineers, a short proposal deck for a board or leadership, or a short architecture memo for a module. Not for student lessons or tutoring (use lesson-architect) and not for producing the fit-gap analysis itself.
license: Apache-2.0
---

# Deck Architect

Build a deck that moves specific knowledge to experts and gets decisions. Slide count, polish and confident claims do not make a good deck. A good deck gives the room the tables, formats, comparisons and open points they need, in an order they can follow.

## Choose the recipe

A recipe fixes who the deck is for, how deep it goes and what the checker enforces. Pick one from the request, record it in the blueprint as `Recipe: <name>`, and ask only if two recipes fit equally well.

| Recipe | Use it for | Shape | Read |
|---|---|---|---|
| `briefing` (default) | Experts meet a design or system they don't know yet | About 2 min per slide; tables, formats, a running example, open points | [briefing.md](references/briefing.md) |
| `compare` | A new design (the target) shown in detail next to an existing one (the base) the room can learn fast | Briefing shape, built on comparison tables: features, terms, formats, behaviour | [briefing.md](references/briefing.md), [compare.md](references/compare.md) |
| `board` | Leadership is asked to back an approach | At most 6 slides; few, short bullets; one diagram; no formats or internal names | [board.md](references/board.md) |
| `memo` | Engineers need one module's architecture before design starts | A Word memo of one or two pages from the team template; plain bullets, one heading level, open points last | [memo.md](references/memo.md) |

The same source can feed more than one recipe, for example a compare deck for the engineers and a board deck for leadership. Each deck has its own blueprint.

Always read [references/slides.md](references/slides.md) and [references/voice.md](references/voice.md) before writing slides.

## Workflow

### 1. Brief

- Read every source in full before planning. For the compare recipe, prefer a fit-gap or mapping document as the input (see `compare.md`, Inputs).
- Pin down:
  - the audience groups (what each knows, lacks, leaves with, and what is asked of them);
  - the minutes, and from them the slide budget (about 2 minutes per main slide);
  - the output: Marp, PowerPoint or both, and a template if given;
  - the scope;
  - the must-not-say items from the user's instructions.
- Ask at most one or two questions, and only when the answer changes the deck. Otherwise write down your assumptions in the blueprint.
- Record each source as `Source: <path> sha256=<16 hex>` (`sha256sum file | cut -c1-16`).

### 2. Blueprint, then review 1

Fill [assets/deck-blueprint-template.md](assets/deck-blueprint-template.md) and save it as `<deck>.blueprint.md` beside the deck. For each slide, give its main object (table, format, diagram), its notes, and why it is main. Apply the main-or-backup test from `briefing.md` to every slide. In the board recipe, write out each slide's bullets word for word instead.

**Stop and ask the user to review the blueprint.** The user may stage the file and diff your next version, so always edit the blueprint in place. Never rewrite it into a new file.

When the user corrects you, turn the correction into a rule straight away:

- a wording correction goes into `## Must not say`;
- a framing correction goes into `## How the deck should read`;
- a fact correction goes into the running example or the doubts table.

Then change the slides.

### 3. First draft, then review 2

A blueprint does not show how the talk will feel, so the user also reviews a first draft before any checking is done.

- Start from [assets/deck-template.md](assets/deck-template.md) and use only the Markdown subset in `slides.md`, section 5. Every main slide gets speaker notes. Recompute the running example's numbers with a script in your working area.
- Build the draft in the requested output, for example `build_deck.py <deck>.md [--template T.potx] --no-render`.
- **Stop and ask the user to review the draft.** Do not run the qualification passes in step 4 yet. Apply the user's changes to the blueprint first, then to the deck, in place, and repeat until the user approves the draft.

Only when the user explicitly asks to skip the reviews do you run straight through. Never offer that option.

### 4. Qualify the approved draft, in separate passes

Follow [references/quality-review.md](references/quality-review.md):

1. `check_deck.py <deck>.md --blueprint <deck>.blueprint.md` covers structure, voice, must-not-say and drift. Fix every FAIL.
2. `build_deck.py <deck>.md [--template T.potx] [--html]` builds the outputs and runs the render checks, in desktop PowerPoint when it is reachable (also from WSL), otherwise in LibreOffice with a WARN. Fix every FAIL in the Markdown, never in the PowerPoint. See [references/tooling.md](references/tooling.md) to install the tools without sudo.
3. Visual inspection: have a subagent look at the contact sheets (use a cheaper vision-capable model, or the one the user named).
4. Persona review: have a subagent do a cold read for each audience group, always including the owner of any neighbouring block.
5. Correctness audit: check numbers, "same as" claims, the example's actor and order, and the open points against the sources.

### 5. Revise and deliver

Fix what the passes found and run the automated checks again. Then deliver with a short note in your reply covering: files written, checks run and their results, what was verified and how, what was not done, and the assumptions made.

## Paths

Paths are relative to this skill's directory (`<skill-dir>`, typically `~/.copilot/skills/deck-architect`). `check_deck.py` uses only the Python standard library. `md2pptx.py` and `build_deck.py` need `python-pptx`, `pymupdf` and `pillow`, plus the tools that `scripts/setup_tools.sh` installs.
