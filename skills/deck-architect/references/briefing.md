# Briefing experts

A technical deck for experts moves knowledge they lack and gets decisions. They are not students, so the deck has no exercises, no learning check and no basics. Every slide has to earn the room's time.

## 1. Know the room before choosing content

List each audience group in the blueprint, with:

- what they already know (assume it; do not explain it);
- what they lack (this is the content);
- what they need to leave with;
- what is asked of them, as opposed to decided for them.

Groups often differ. A design lead knows the new design but not the old block it builds on. The owner of a neighbouring block knows their own block, but not the interface you need from it. Content for one group should not bore or talk down to the other. When a point belongs to another group (their block, their roadmap), present it as a question to them, not as a decision.

## 2. Spend slides on what they lack

Experts already know the general topic. If the room does address translation, caching or scheduling every day, do not explain what those are. Spend the time on:

- the specific system they don't know: its structure, names, formats and rules;
- side-by-side comparisons with what they do know;
- the formats themselves: bit layouts, field tables, message fields, state machines, check order, error codes;
- a running example with real-looking numbers that goes through the formats;
- the open points and what each one decides.

For this audience, tables and formats are the content, not the backup. A slide that says "the region table is flexible and efficient" teaches nothing. A slide with the region entry's fields, their widths, and their counterpart in the old design teaches a lot.

## 3. Main or backup: the test

For every slide, ask: does the room need what's on this slide to follow the talk or to make today's decisions?

- **Main:** tables, formats, diagrams, flows and the example that the rest of the talk builds on. Also the open points and decisions.
- **Backup:** derivations, full formulas, rare corner cases, the long version of a table whose short version is on a main slide.
- **Cut:** slides that only claim or summarise. Examples are "why we are here", "four key benefits", "summary", "next steps" with no owners or dates, and a list of section titles. If a sentence on such a slide is needed, move it into the notes of a real slide.

A common failure is to swap these by accident, so that claim slides end up in main and the technical tables in backup. Check the order once more after the blueprint is drafted.

## 4. Budget

- Start from the minutes: about 2 minutes per main slide. A 30-minute slot with discussion gets about 12 to 15 main slides.
- Write the budget into the blueprint (`Slide budget:`) and keep to it. When a slide is added, another one goes or merges.
- Backup slides do not count against the budget, but more than a handful means the main story is unclear.

## 5. Structure that works for a design briefing

1. Title slide. Notes hold what the presenter says first: who they are in this context, the scope, and the main open point.
2. The thing they don't know, in one diagram plus one table (structure, levels, names). Explain names once, here.
3. The map from what they know to what they don't. In the compare recipe this is the feature table (see `compare.md`).
4. Formats, one per slide, each next to its counterpart.
5. The running example through the formats.
6. Flows and ordering: updates, commits, error paths.
7. The hard part, which is usually where the open points are.
8. Open points and decisions, as a table: point / why it matters / who decides. Name the decisions asked today.

Group these into 3 or 4 parts with minutes. The parts are for the presenter. Don't add agenda slides unless the talk is longer than about 40 minutes.

## 6. Depth goes in the speaker notes

Speaker notes carry what the presenter says and what they should be ready for:

- the sentence that explains why the slide is there;
- the precise numbers behind a rounded cell;
- likely questions with a short answer (see the doubts table in the blueprint);
- facts the presenter must not get wrong.

Every main slide has notes. If a note grows beyond a short paragraph, the extra depth probably belongs in a backup slide.

## 7. The running example

Pick one concrete case that goes through most of the main slides, such as a request, a packet, a transaction or an update. Use believable values (addresses, sizes, IDs) and check every number with a script. Show the same example on the error path or the hard path later. That shows the edge without bringing in a new example.

Check the domain facts of the example against the source, the same way you check the numbers. That covers who issues the request, which unit decides what, and what happens first. A wrong actor in the example is a correctness error, not a style problem.

## 8. Open points and decisions

A briefing ends with what the room must settle, not with a summary.

- Each open point: what it is, why it matters (what it changes), and who decides.
- Points owned by another group are asked, not decided.
- Name the decisions you want today. If none is asked, say what the next step is and who owns it.
