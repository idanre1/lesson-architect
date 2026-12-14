# Review: Quota service v2 (synthetic compare deck)

Deck: `deck.md` · Blueprint: `deck.blueprint.md` · Source: `source-fit-gap.md` · Recipe: compare · Room: gateway engineers, the ingest team (tbucket users), SRE.

The example skips the two user reviews: it was built for the repository, not for a presenter, and the reviews below stand in for them. A real run stops after the blueprint and again after the first draft.

## Qualitative checks

| Check | Verdict | Evidence |
|---|---|---|
| Every leave-with point is carried by a main slide | PASS | The blueprint's leave-with table maps points 1-5 to slides 3, 2/4, 5, 6/7/8 and 9. The persona review answered "yes" or "partly" for each point; the partly answers were term gaps, fixed (see below). |
| Each main slide shows something the room can check | PASS | Every main slide carries a table, a format or a diagram; `check_deck.py` passes "Main slides carry a table, format, diagram or code". The persona review flagged three unsupported claims ("no drift", "everything else behaves as in tbucket", the over-admit as "one share"); all three were removed or quantified. |
| Terms are explained before they are used | PASS | After revision: fill time defined on slide 2; "short of the cost" and "has cost" on slides 3 and 6; share and generation on slide 4; units on slide 7 are tokens per second. First draft: PARTIAL (eight terms used before they were explained). |
| Target-first framing holds | PASS | The deck is organised by v2 feature; tbucket appears only as the column a feature builds on; no derivation, effort or left-out-parts wording (`Target-first framing` and `Target-first wording` pass; the persona review found none). |
| Numbers and formats checked against the source | PASS | `check_numbers.py` recomputes the running example, the one-take-per-bucket comparison, the reload figure (3.2 vs 4.0), the node-join over-admit (6.4 tokens), the overflow (53 and 13 days) and the 24 MB figure. Formats checked against section 4 of the source. First draft: FAIL (the reload and over-admit figures were stated loosely, and the slide 9 decider did not match the source). |
| Renders cleanly | PASS | `build_deck.py --html --marp-png`: no FAIL; one WARN (Calibri not installed, render uses DejaVu Sans). Visual subagent: first draft had an unreadable flowchart (6 pt labels); after two revisions the diagram check reports labels at 12 pt or above. Third visual pass: one defect, a narrow last column in the Marp table on slide 9, fixed by shortening the header and cells. |
| Audience personas can follow it | PASS | Two cold reads (a gateway engineer new to tbucket, the SRE deciding fail-open). The second pass found 8 of 10 fixes resolved and two gaps (chart vs text on slide 6, the deny path on slide 9), both then fixed. |

## Structural and render checks

```bash
python3 ../../skills/deck-architect/scripts/check_deck.py deck.md --blueprint deck.blueprint.md
uv run --with python-pptx --with pymupdf --with pillow python ../../skills/deck-architect/scripts/build_deck.py deck.md --html --marp-png
```

- `check_deck.py`: 23 passed, 0 warnings, 0 failed, on the first draft and on the final deck. As with lessons, passing it said nothing about the problems the reviews found.
- `build_deck.py`, first draft: all checks passed, because diagram text sits inside an image. The visual subagent caught the 6 pt flowchart labels. This led to the "Diagram labels at least 12 pt" check, which reported 6.2 pt, then (after its formula was corrected for Mermaid's fit-to-width rendering) 10.0 and 11.3 pt for the next two versions, then passed.

## What changed between the first draft and the final deck

- Slide 2: "no drift" replaced by "refill rounds down, never refills early"; fill time defined.
- Slide 3: the notes no longer claim the rest behaves as in tbucket; "short of the cost" defined.
- Slide 4: the rule and decision rows say what v2 adds to the tbucket counterpart; share size given as rule / live nodes.
- Slide 6: full-width left-to-right flowchart with four ranks; "has cost", a route with no rule, and shadow rules in one sentence under it. The source was edited to pin the route-without-rule behaviour (hash updated in the blueprint).
- Slide 7: units and "after refill" column names.
- Slide 8: "tenant first" for the one-take comparison; the reload row now gives an observable effect (3.2 vs 4.0 tokens at 0.6 s).
- Slide 9: the decider traced to the source (SRE); the deny option says what the client would get; the over-admit quantified for acme; the owner column shortened so it does not wrap in Marp.
- Backup: overflow given for both the node share and the fleet rate.

## Not done

- No real presenter or room; the personas are agent reads.
- PowerPoint checked through a LibreOffice render with substitute fonts, not in PowerPoint itself.
