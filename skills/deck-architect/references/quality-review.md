# Quality review for decks

Run these passes once the user has approved the first draft (see SKILL.md, steps 2 and 3), in this order. Then fix what they find and run them again. Passing a pass only proves what that pass checks. Do not run them on a draft the user has not reviewed yet, unless the user explicitly asked to skip the reviews.

## 1. Structural and voice check (automated)

```
python3 <skill-dir>/scripts/check_deck.py deck.md --blueprint deck.blueprint.md
```

It checks:

- the Marp front matter and that every slide has one title;
- that the title slide comes first and the backup divider comes after the main slides;
- speaker notes on every main slide;
- the main slide count against `Slide budget:`, and the main slide titles against the blueprint;
- the blueprint's must-not-say list, in slides and notes;
- for compare decks, the derivation and left-out phrasing;
- for board decks, the slide count, bullets per slide, words per bullet and table size;
- voice: emoji, symbols, marketing words, bold chains and ID-like tokens;
- placeholders, unknown raw HTML and Mermaid block types;
- table size;
- slides that only claim (no table, code, diagram or image);
- source drift: every `Source:` line in the blueprint with a `sha256=` value is hashed again.

FAIL blocks delivery. WARN must be read, and is then either fixed or explained in the delivery note.

## 2. Render check (automated)

```
python3 <skill-dir>/scripts/build_deck.py deck.md [--template corp.potx] [--html]
```

This builds `deck.pptx` (and the HTML with `--html`), renders the PowerPoint to PDF and PNG through LibreOffice, and checks:

- text that runs past the slide edge or into the footer band, and text that overlaps other text;
- the smallest font on each slide against the 12 pt floor, and the label size of each Mermaid diagram as placed;
- whether the template's theme font is installed (if not, the render uses a wider substitute and text is sized for it);
- slide, notes and table counts against the Markdown.

It writes contact sheets (`deck.build/sheet-*.png`, 6 slides each) for the visual pass. When LibreOffice is missing, it reports the render as not done. Never claim it was done in that case. See `tooling.md` to install the tools.

## 3. Visual inspection (subagent)

Looking at slide images costs a lot of context, so give it to a subagent. Use a cheaper vision-capable model when your environment lets you pick one. Give it the contact sheets and this brief:

> You are checking rendered presentation slides for layout problems only, not content. For each slide number, report any of: text cut off or overlapping, text too small to read from the back of a room, a table cell broken mid-word, a diagram too small or unreadable, empty space over half the slide, inconsistent styling between slides. Answer as a table: slide / problem / suggested fix. Say "no problems" for clean slides. Do not comment on wording.

Fix the problems in the Markdown, then rebuild. Do not edit the PowerPoint.

## 4. Persona review (subagents)

Have a fresh reader do a cold read for each audience group in the blueprint. Give each one the deck Markdown (slides and notes), the group's row from the brief, and this brief:

> You are <group description>. You know <what they know>. You do not know <what they lack>. Read this deck as if you were in the room. Report: (1) any slide where you would be lost, and the term or step you were missing; (2) any slide that tells you nothing you need, or only makes claims; (3) any slide that talks down to you; (4) the questions you would ask, per slide; (5) anything that sounds like marketing or that hides how a decision was made; (6) anything that you, as <group>, would object to being decided for you. Be specific: slide number and quote.

When the room includes a neighbouring block's owner, always run that persona. They are the ones who catch decisions made for them.

## 5. Correctness audit (facts)

- Recompute every number in the running example with a script. Keep the script in the working area, not in the deck.
- Check every "same as in <base>" cell and every format against the source: widths, encodings, order and names.
- Check the domain facts of the example against the source: who issues the request, which unit decides what, and what happens first.
- Check each open point against the source: is it really open, and does the "who decides" fit the source?

## 6. Drift

If a source changes after the blueprint was approved, do not patch the slides blindly. Diff the source, list the slides it affects, update the blueprint first (in place, so the user can diff it), then the deck. Update the `sha256=` values last.

## 7. Delivery note

In the reply, not in the deck, give:

- files written;
- the checks run and their results (including WARNs that were left on purpose);
- what was verified, and how;
- what was not done (for example "PowerPoint not rendered: LibreOffice not available");
- the assumptions made in the brief.

## 8. Review record (examples and evals)

The examples in the repository carry a `review.md` with a table whose first column holds the check names from `evals/cases.json` (`deck_qualitative_checks`) and whose second column holds the verdict (PASS / PARTIAL / FAIL), with evidence after it.
