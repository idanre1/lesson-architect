# Slide craft and the deck format

## 1. One slide, one job

- The title says what the slide shows ("Region entry: 192 bits", "Check order and status codes"). Use plain technical titles, not slogans and not questions.
- Each main slide has one main object: a table, a format, a diagram or a short code block. Add at most a line or two of text above or below it.
- If a slide needs two objects, use two columns (`cols`) or split it into two slides.
- If the text only claims or summarises, it goes in the notes or is cut (see `briefing.md`, main or backup).

## 2. Readability in the room

- **Minimum font:** 12 pt in PowerPoint. The build fails below that. Aim for 14 pt or more for tables. When a slide only fits by shrinking, split it or move rows to backup.
- **Tables:** about 10 body rows and 6 columns at most on a main slide. Keep cells short and leave the explanation to the notes. Bigger tables go to backup or get split. The central comparison table may run longer if the font stays above the floor.
- **Code and layouts:** 12 lines at most. Long walks become a table with one row per step.
- **Colour:** never the only carrier of meaning. Use a column or a word ("New", "None").
- **Numbers:** the rounded values go on the slide and the exact values in the notes. Use the same units on every slide.

## 3. Diagrams

Use Mermaid for structure, flows and sequences. Keep diagrams small (about 8 nodes) and left to right for wide slides. Labels should be the same terms used in the tables.

In PowerPoint, these become native, editable shapes in the template's colours, with text sized like the rest of the slide:

- **Mermaid flowcharts** (`flowchart LR|TD`, or `graph`) with at most 16 nodes and 7 layers and no `subgraph`. Supported: rectangles, rounded and decision nodes, arrows with `|labels|` or `-- label -->`, dotted and thick links. `style X fill:...` or `class X ...` marks a node as the accent (filled) node.
- **ASCII chains** in a plain code block: one line `A --label--> B --> C`, with any number of dashes. An optional second line holds a short description under a node; it must start under that node's name.
- **Timelines** in a plain code block: three or more lines that each start with a time (`t0`, `5 ms`, `12:30`), followed by the event. They become a Time | Event table.

Every other Mermaid type (`sequenceDiagram`, state diagrams, flowcharts with subgraphs) is rendered to an image. Text inside an image shrinks with the image: a top-down flowchart in half a slide ends up with 6 pt labels. Give such a diagram the full width, use short labels, and put the detail in a sentence under it. `build_deck.py` fails an image diagram whose labels come out under 12 pt. Box drawings made of characters (`+--+`, `|`, `┌─┐`) stay as code text in PowerPoint; `check_deck.py` warns "Text diagrams convert to shapes".

- Structure or levels: `flowchart LR`, or an ASCII chain.
- Request and response, or an ordering problem: `sequenceDiagram`, or a timeline.
- Bit layouts: a table (field, bits, meaning, counterpart), not a diagram.

## 4. Speaker notes

Each main slide has notes: what to say, the exact values, and the likely question with its answer. Write the notes in the same plain voice as the slides (see `voice.md`); they are also shared. Title and divider slides may have notes. Backup slides need notes only when the content is not obvious.

## 5. The deck file (Marp Markdown)

The deck is a single Markdown file, used as the source for both outputs:

- **HTML/PNG:** Marp renders it.
- **PowerPoint:** `scripts/md2pptx.py` converts it. It produces native text, tables and pictures (not screenshots), so people can edit it. The file is always regenerated from the Markdown, so edits made in PowerPoint are lost on the next build. Make changes in the Markdown.

Start from `assets/deck-template.md`. The converter understands exactly this subset:

| Element | Syntax |
|---|---|
| Slide break | a line with `---` |
| Title slide | `<!-- _class: lead -->` on the first slide |
| Section divider | `<!-- _class: divider -->` |
| Backup divider | `<!-- _class: divider backup -->`; every slide after it is backup |
| Slide title | one `# Title` per slide |
| Paragraph, bold | plain lines, `**bold**`, `` `code` `` |
| Lists | `- ` or `1. `, nested by 2 spaces |
| Table | GitHub pipe table; `<br>` for a line break inside a cell |
| Code block | fenced with three backticks |
| Diagram | fenced `mermaid` block; flowcharts, ASCII chains and timelines become native shapes or tables (section 3) |
| Image | `![](path.png)` on its own line |
| Two columns | `<div class="cols">` with two child `<div>` blocks |
| Smaller text | `<div class="small">` or `<div class="tiny">` around blocks; caps the size at 17 or 15 pt (the slide still gets the largest size that fits, down to the 12 pt floor) |
| Side note | `<p class="note">text</p>` |
| Speaker notes | any other HTML comment `<!-- ... -->` |

Leave a blank line after each opening `<div ...>` and before each `</div>` so that Markdown inside them still renders in Marp. Anything outside this subset is dropped or shown as plain text in PowerPoint. The checker warns about raw HTML it does not recognise.

## 6. Templates

When the user gives a PowerPoint template (`.potx` or `.pptx`), pass it to the build with `--template`. The converter:

- deletes the sample slides the template contains;
- uses a title-only layout for content slides, the template's title layout for the `lead` slide, and its divider layout for `divider` slides. It picks these by name, and `--layout-content` / `--layout-title` / `--layout-divider` override the choice;
- fills the title placeholders, removes the empty ones, keeps the slide number, and draws the body in the space under the title;
- takes fonts and colours from the template theme, and copies table cell styling (header, first column, body fill, gutters) from a sample table in the template when there is one;
- sizes each slide's body text from 20 pt down until it fits, measuring with the theme font's own files, and gives table columns at least the width of their longest word, so identifiers never break.

Without a template, the converter uses a plain 16:9 theme. Run `md2pptx.py --list-layouts template.potx` to see the layout names.
