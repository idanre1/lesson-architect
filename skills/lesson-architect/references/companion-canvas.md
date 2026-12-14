# Companion canvas

A notebook lesson gets a companion page, `<lesson-name>.companion.html`, saved beside the notebook. It holds small explorables (sliders and charts) that respond instantly in the browser, with no kernel. The `lesson-architect-companion` canvas (the `extensions/lesson-companion` user-scope extension in this repository, installed at `~/.copilot/extensions/lesson-companion`) opens it in a Copilot canvas panel and saves the learner's slider values.

The technical contract (HTML skeleton, the `LA`, `LAPlot` and `LARand` APIs, routes, storage) is in [the extension README](../../../extensions/lesson-companion/README.md). Read it before writing a page; `extensions/lesson-companion/demo/demo.companion.html` is a complete small example.

## What goes in the companion

- **One panel per idea worth playing with**, usually 3–5 panels: a parameter whose effect is easier to *feel* than to read (a tail index, a threshold, a window length, a step-through of an algorithm).
- **Each panel matches a notebook part.** Give it the part's letter in its heading (for example "C3. FOCuS: the convex hull") and one or two sentences that say what to move and what to look for.
- **The notebook stays the source of truth.** Every number the prose relies on comes from a notebook output. The companion is for intuition; never quote a companion number in the notebook.
- **Same models, same conventions.** Use the notebook's definitions (for example the unit-variance t, the same LLR or GLR formula, the same one-sided choice). If the companion simplifies (fewer days, fewer samples, a fixed seed), say so in the panel text.
- **Seeded and cheap.** Use `LARand.rng(seed)` and a "Resample" button that moves to the next seed. Keep each redraw well under a second; reduce sample sizes rather than freezing the page.
- **Accessible.** Use `LA.slider`, `LA.select`, `LA.checkbox` and `LA.button` (they add labels and save state), and report each result in a sentence with `LA.status` or a visible `role="status"` line, not only in the chart.

## Workflow

1. Draft the panels after the notebook's experiments are fixed, from the blueprint's list of experiments.
2. Write the page (self-contained; assets only via `/_la/...`; no CDNs).
3. Test it before delivery: open it through the companion server (the canvas, or the extension's server in a headless browser), move every control and press every button, and check that the console has no errors.
4. When the canvas runtime is available, open it with `open_canvas` (`canvasId` `lesson-architect-companion`, input `{ "path": "<absolute path>" }`), call `focus_panel` for one panel and `get_state`, and reopen with the same `instanceId` to confirm the state persists.
5. In the delivery note, say whether the companion was opened in the canvas or only tested headlessly.

If no canvas runtime exists, still ship the page: it documents the explorables and works as soon as the extension is installed.
