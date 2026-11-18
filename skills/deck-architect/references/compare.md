# Compare recipe: a new design, table by table against a known one

Use this recipe when the talk presents a new design (the **target**) to people who will build or review it, and an existing design the presenter knows well (the **base**) supplies many of its features. The point is to move knowledge fast, in detail. Once the room knows which base feature each target feature builds on, they can reuse what they know about the base. The deck is a set of comparison tables: features, terms, formats and behaviour, each target item next to its base counterpart.

## 1. Framing: start from the target

The deck is about the target design. The base appears as the source of features, never as the thing being edited.

- Organise by **target features**, not by base modules. For each target feature, give the base feature it builds on and what is new.
- Describe base features by what they do ("a per-key bucket that refills on read"), not by module, file or RTL names. Names the room needs are explained once.
- List only what the target uses. Do not add a list of base parts left out, removed or "not taken". Each one of those makes the room ask why, and it turns the talk into a review of the base design.
- Do not describe how the target was derived. Avoid words like "take", "copy", "fork", "clone", "adapt", "strip", "drop", "remove", "keep" or "port" when they apply to the base design. Write "builds on", "same as in <base>", "new in <target>".
- Avoid effort and cost language ("small change", "cheap", "only glue"). The room is judging the design, not the schedule. Effort belongs in a different meeting.

A feature with no base counterpart says "None" in the base column and appears in "New". Don't stretch a comparison just to fill the cell.

The user may describe the approach in their own words, for example "opt-in, not opt-out" or "reuse the old block". Those words are for you, not for the deck. Unless the user asks for them, keep such framing words out of the slides.

## 2. The slides this recipe needs

On top of the briefing structure in `briefing.md`:

1. **The base in one slide.** A diagram of its structure plus one table: each level or part, what it is, what it holds, and what it checks or decides. Explain the base names here. After this slide, base names appear only in base columns.
2. **The feature table.** This is the central slide, with three columns: *target feature / base feature it builds on / new in target*. Keep the cells short, with one row per target feature. Put rows with "None" in the base column last. The notes say which rows are the new work.
3. **Terms and levels side by side.** Use one table that combines the target terms and their base counterparts: where each lives, its entry size, and what it tells you. Use this when the target renames or reshapes concepts. Without it the room translates in their heads all through the talk.
4. **Formats next to their counterparts.** One slide per entry format (bit layout table), with a column or a mark for fields that have a base counterpart.
5. **Behaviour that differs.** When a target concept looks like a base concept but behaves differently, give it its own slide. Put "what the base mechanism does" next to "the jobs the target needs", and mark which jobs are new.

## 3. Inputs

Choose the input route in this order:

1. **A fit-gap or mapping document** (for example the output of a module-migration analysis, or any document that maps target requirements to base features). This is the preferred input. Use its terms table, level map, feature-to-base map, formats and open items. Don't redo the analysis. When the document and the specs disagree, treat the document as authoritative and note the disagreement in the blueprint.
2. **The two specifications and no mapping.** Do a light analysis. Go through the target requirements one at a time. For each one, find the base feature that provides the mechanism, or record "none". Note what is new. Keep the result as a table in the blueprint's working notes, not as slides, and mark it unverified. If there are more than about 20 requirements, or the mapping matters for a decision, tell the user that a proper fit-gap analysis should come first.
3. **Only a description in the request.** Ask for the documents. A compare deck built from memory states things about the base that nobody has checked.

Record every source with its hash in the blueprint (see `quality-review.md`, drift).

## 4. What still needs care

- **Hidden derivation leaks in notes too.** Speaker notes are read aloud and shared. The same must-not-say list applies to them.
- **"Same as" claims need a check.** For every "same as in <base>" cell, confirm against the base spec that the behaviour really is the same: widths, encodings, order of checks, and error handling.
- **Counterparts are not always one to one.** When one target concept maps onto parts of two base concepts, say so in the terms table. Don't pick the closer one.
- **The base owner presents.** Often the presenter owns the base design. Their notes can use base detail freely. The slides should still read as a design talk about the target.
