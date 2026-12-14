# Memo recipe: a short architecture memo for one module

Use this recipe when engineers need one module's architecture on one or two pages: the module designer, verification, and the owners of the neighbouring modules. The memo says what the module does, what it connects to, how a request moves through it, and what is still open. Formats, bit layouts and requirement tracing stay in the source documents.

The memo is written in Markdown first, then moved into the team's Word memo template.

## 1. The rules

- **One or two pages.** If it grows, move the detail to the source document and name it.
- **One heading level.** Use Heading 1 only. The template numbers the headings; add no other numbering.
- **Plain bullets.** One level of nesting at most. No lettered or roman lists, no numbered steps unless the order is the point (a check order may use a short numbered list).
- **A bullet is a short sentence.** It says what the module does, holds or decides. Not a label, not a paragraph.
- **At most one small table,** and only when a list of ports or fields reads better as a table. No bit layouts.
- **Decided and open are kept apart.** The body states decisions. Everything undecided goes in the last section, one bullet each.
- **Block names are fine.** The readers use them. Requirement IDs are left out of the body unless the blueprint says otherwise.

The voice rules in `voice.md` apply.

## 2. Write like a person

These patterns make text read as machine-written. Put the ones that matter to the user in the blueprint's `## Must not say` list.

- No em dashes. Use a comma, a colon or a new sentence.
- No bold label at the start of a bullet ("**Region table:** holds ...").
- No symbols in text: arrows, ticks, braces, `≤`, `≥`. Write "to", "at most", "at least".
- No filler words: ensure, leverage, robust, seamless, comprehensive, crucial, critical, key, delve, streamline, facilitate, "in order to", "it is important to note".
- No rhythm triplets ("fast, simple and safe"), no intro line that restates the title, no summary or conclusion section.
- Vary how bullets start. Ten bullets that all open with a verb read like a generated list.
- Write units and names the way the team does (4 KB, 64B read, L1, L2).

## 3. Sections

Keep this order. Drop a section that has nothing to say; rename one when the module calls for it.

- Title block, from the template: title, contact, date, revision.
- **Purpose:** two to four bullets. What the module does, where it sits, what it does not do.
- **Interfaces:** one bullet per port or FIFO: direction and what it carries.
- **Operation:** the request flow in order, five to ten bullets.
- **Configuration:** what software programs and how a change takes effect.
- **Errors:** what is checked, what is reported, how a failed piece affects the request.
- **Built on:** the existing blocks the module reuses and what is new. Optional.
- **Performance:** what performance simulation must confirm. Optional. A number still to be measured goes here, not under open points.
- **Open points:** undecided architecture only, one bullet each, with an owner when known. Anything another module or memo owns goes to that module, not here.

## 4. Workflow

The two reviews from `SKILL.md` apply, with these changes:

- **Blueprint.** Use [assets/memo-blueprint-template.md](../assets/memo-blueprint-template.md). Write every bullet of the memo word for word, as in the board recipe, so the user reviews the actual wording. Record decisions taken in conversation as sources too.
- **Draft.** Copy the approved bullets into `<module>_memo.md`. Then build the Word file with `scripts/build_memo.ps1` (usage in its header). It opens the template in Word through COM, fills the title block, replaces the body and saves a copy, so the template's sensitivity label and DRM carry over. Never rebuild the .docx with python-docx or pandoc; that would drop the protection.
- **Checks.** `check_deck.py` does not read memos. Check by hand: page count (the build script prints it), the must-not-say list (`grep -n -i -E`), the voice rules, and every fact against its source. Confirm the output still has `Permission.Enabled` and the label when reopened in Word. For a visual check, render pages from Word's `Pages(i).EnhMetaFileBits`; PDF export is blocked on labelled files. The EMF render makes text look heavier than it is.
