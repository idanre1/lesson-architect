# Board recipe: propose an approach in six slides

Use this recipe when the presenter asks a board, a steering group or senior leadership to back an approach. The room knows the product and the problem area, but they will not read formats or tables. They need the idea, why it is the right one, what it risks, and what they are asked to decide.

## 1. The rules

- **At most 6 slides, including the title.** No agenda, no backup, no appendix. Depth goes in the speaker notes.
- **Few bullets.** At most 4 on a slide, and fewer is better. A slide can also be one diagram, or one small table with no bullets. When the user allows more on one slide, record it in the blueprint under `## Exceptions` as `- Slide 5: up to 8 bullets -- <reason>`, and the checker allows it on that slide only.
- **Few words per bullet.** Aim for 3 to 6 words. A bullet is a label the presenter talks to, not a sentence to read out. The checker fails a bullet over 8 words.
- **No paragraphs on slides.** One short line under a diagram is the most.
- **Small tables only:** at most 4 rows and 3 columns.
- **No formats.** No bit layouts, field lists, register names, status codes or address math. They go in the notes, or in a separate compare or briefing deck.
- **No internal names.** Name the parts by what they do ("on-chip region table", "page tables in host memory"). Don't name prior designs, internal blocks, code names or requirement IDs unless the user wants them. Put every such name in the blueprint's `## Must not say` list, so the checker enforces it.
- **One recommendation.** The deck proposes one approach. Alternatives appear only as a short comparison that shows why this one.

The voice rules in `voice.md` apply here too: facts over adjectives, no marketing words.

## 2. The six slides

Adjust the titles to the topic. Keep the order: what is needed, the idea, why it is safe, why this way, what is open, the ask.

1. **Title.** The title names the topic. The subtitle states the recommendation in one line.
2. **What we need.** 3 or 4 bullets with the requirements that shape the design, as numbers where possible (capacity, count, rate).
3. **The proposal.** One diagram of the approach, from input to output, with 3 to 5 boxes. At most 3 bullets under it.
4. **The hard part, handled.** The one risk the board would worry about (safety, correctness, change at run time) and how the design handles it. A small diagram or 3 bullets.
5. **Why this approach.** A small table: choice / what it gives us. Or 3 bullets. Lower risk, reuse of proven work, schedule and cost of ownership belong here, in the presenter's words.
6. **The ask.** The decisions asked today, and the open points with an owner each. At most 4 bullets.

## 3. What to plan in the blueprint

- `Recipe: board` and `Slide budget: 6`.
- The board's decision, in one sentence. Every slide should support it.
- The one hard part the board will ask about, and the one-line answer.
- The must-not-say list: internal names, prior designs, IDs, and any framing the user ruled out.
- For each slide, the bullets as they will appear, so the user can review the actual words. Word counts are part of the review.
- Speaker notes: the numbers and the reasoning behind each bullet. The notes may be technical; the presenter uses them for questions.

## 4. What the checks do

`check_deck.py --recipe board` (or `Recipe: board` in the blueprint) fails when the deck has more than 6 slides, more than 4 bullets on a slide (or more than an exception allows), a bullet over 8 words, or a table over 4 rows or 3 columns. It warns on backup slides and on prose lines over 12 words. It does not ask for a table on every slide.
