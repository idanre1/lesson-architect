# Lesson Companion canvas

A Copilot canvas extension that opens a lesson's `<lesson>.companion.html` (small interactive explorables: sliders plus SVG charts) in a canvas panel. It saves the learner's control values and lets the agent focus a panel or read the learner's state.

Each open instance runs its own HTTP server on `127.0.0.1` with an ephemeral port. The page is plain web content with no host bridge. It talks only to same-origin routes. The extension stays dormant until the canvas is first opened or one of its actions is called, because `extension.json` declares the canvas.

## Canvas

| Field | Value |
|---|---|
| id | `lesson-architect-companion` |
| displayName | Lesson Companion |
| input | `{ "path": "/abs/path/to/lesson.companion.html" }` |

The `path` must:

- be absolute;
- name an existing regular file that is at most 2 MiB;
- end in `.companion.html`, both as given and after symlinks are resolved.

Any other path fails with a `CanvasError` whose code is `invalid_input`, `not_found`, `not_a_file`, `too_large` or `io_error`.

`open` returns `{ url, title }` and is idempotent per `instanceId`. Reopening with the same file reuses the live server. Reopening with a different file stops the old server and starts a new one. Closing the instance stops its server.

### Actions

| Action | Input | Result |
|---|---|---|
| `focus_panel` | `{ "panel": "<id>" }` (`^[A-Za-z][\w-]{0,63}$`) | `{ ok: true, panel, connectedClients }`. Sends a `focus` event to the open page, which scrolls to `#<id>`, adds class `la-focus` and announces the panel. |
| `get_state` | `{}` | `{ path, updatedAt, panels: { <panel>: { <key>: value } } }`: the saved learner state for the file. `updatedAt` is `null` before anything is saved. |
| `reload` | `{}` | `{ ok: true }`. The page reloads; the file is re-read on every `GET /`. |

Calling an action on an instance that is not open fails with `not_open`.

## HTTP routes (per instance)

| Route | Behaviour |
|---|---|
| `GET /` | The companion file, read fresh on each request. Sent with `Cache-Control: no-store` and a CSP that allows only the page's own origin plus inline scripts and styles. |
| `GET /_la/companion.js`, `/_la/plot.js`, `/_la/rand.js`, `/_la/base.css` | Client assets from `assets/`. |
| `GET /_la/state` | Saved state as JSON (same shape as `get_state`). |
| `PUT /_la/state` | Body `{"panels": {<panel>: {<key>: number\|string\|boolean}}}`, `Content-Type: application/json`, at most 64 KiB. The body is a patch: listed keys are merged into the saved state. Limits: panel ids and keys match `^[A-Za-z][\w-]{0,63}$`; at most 64 panels × 64 keys; strings ≤ 256 characters; numbers must be finite. Returns the merged state. |
| `GET /_la/events` | Server-sent events: `focus` (`{"panel": id}`) and `reload`. A keepalive comment is sent every 25 s. |

Any other path returns 404. A known path with the wrong method returns 405 with an `Allow` header. Errors are JSON `{ "error": { "code", "message" } }`. Corrupt saved state returns 500 with code `state_corrupt`.

## Storage

State is private to the machine. It is stored outside the repository, in one file per companion file:

```text
<copilot-home>/extension-data/lesson-architect-companion/<sha256 of the file's realpath>.json
```

`<copilot-home>` is `$COPILOT_HOME` when it is set and non-empty, otherwise `~/.copilot`. The directory is created on first save. Each file looks like this:

```json
{ "format": "lesson-architect-companion-state", "version": 1, "path": "/abs/real/path.companion.html",
  "updatedAt": "2026-01-01T00:00:00.000Z", "panels": { "demo": { "nu": 5, "logy": false } } }
```

Writes are atomic: the new state goes to a uniquely named temporary file in the same directory, which is then renamed over the target. Writes to the same file are serialized. Every read checks the format, version, path and shape. If the file is unreadable, corrupt or an unknown version, the error is reported (as a `CanvasError` from `open` or an action, or as HTTP 500 from the routes) and the file is never overwritten. Delete or fix the file to recover. A missing file means empty state.

## Authoring a `*.companion.html`

Write one self-contained HTML file next to the lesson, for example `lesson.ipynb` with `lesson.companion.html`. Rules:

- Load the assets with root-relative URLs. No CDNs: the CSP blocks other origins.
- Each explorable is a `<section class="la-panel" id="<panel-id>">`. The section id is the panel id that `focus_panel` uses and the state key namespace.
- Put controls in a `.la-controls` element inside the panel. Controls are added there by default.
- Inline `<script>` and `<style>` are allowed.

```html
<!doctype html>
<html lang="en">
<head>
	<meta charset="utf-8">
	<meta name="viewport" content="width=device-width, initial-scale=1">
	<title>Lesson 3 companion</title>
	<link rel="stylesheet" href="/_la/base.css">
</head>
<body>
	<section class="la-panel" id="shrink">
		<h2>Shrinkage</h2>
		<div class="la-controls"></div>
		<div id="shrink-plot"></div>
	</section>
	<script src="/_la/companion.js"></script>
	<script src="/_la/plot.js"></script>
	<script src="/_la/rand.js"></script>
	<script>
	LA.slider({
		panel: 'shrink', key: 'lambda', label: 'Shrinkage λ', min: 0, max: 1, step: 0.01, value: 0.5,
		format: v => v.toFixed(2),
		onInput: lam => {
			const x = Array.from({ length: 101 }, (_, i) => i / 100);
			LAPlot.line('shrink-plot', {
				title: 'Shrunk estimate', xlabel: 'raw estimate', ylabel: 'shrunk estimate',
				series: [{ x, y: x.map(v => (1 - lam) * v), name: 'λ = ' + lam.toFixed(2) }],
			});
		},
	});
	</script>
</body>
</html>
```

`demo/demo.companion.html` is a complete example: a ν slider that compares the unit-variance t density with the normal, a log-scale checkbox, and a sampling button.

### `LA` (companion.js)

| API | Behaviour |
|---|---|
| `LA.ready` | Promise that resolves once saved state has loaded. It never rejects. |
| `LA.get(panel, key, dflt)` | Saved value, or `dflt`. |
| `LA.set(panel, key, value)` | Saves a number, string or boolean. Changes are batched into a debounced PUT (300 ms) and flushed on `pagehide`. |
| `LA.status(msg)` | Announces `msg` in an auto-created `aria-live="polite"` region. |
| `LA.onFocus(fn)` | Replaces the focus handler, `fn(panelId, element \| null)`. The default is `LA.focusPanel(id)`, which scrolls, highlights with `.la-focus` and announces. |
| `LA.slider({panel, key, label, min, max, step, value, format?, onInput, parent?})` | `<label>` + `<input type=range>` + `<output>`. The initial value is the saved value if there is one, else `value`. `onInput(v)` is called immediately and on every input. Returns `{ input, get(), set(v) }`. |
| `LA.select({panel, key, label, options: [{value, label}], value, onChange, parent?})` | Saved `<select>`. `onChange(value)` is called immediately and on change. |
| `LA.checkbox({panel, key, label, value \| checked, onChange, parent?})` | Saved checkbox. `onChange(bool)` is called immediately and on change. |
| `LA.button({label, onClick, parent?, panel?})` | Plain `<button type=button>`; not saved. |
| `LA.flush()`, `LA.isSaving()` | Force a save now; whether the server is reachable. |

`parent` is an element or element id. The default is the panel's `.la-controls`, then the panel, then `<body>`. The page reconnects to the event stream automatically. If no server is reachable (for example a `file://` page, a static server, or a failed state load), state lives in memory only and nothing throws. Note that the `/_la/...` URLs themselves resolve only through the companion server. To preview a file elsewhere, point the tags at the files in `assets/`.

### `LAPlot` (plot.js)

`LAPlot.line | scatter | hist | bar(el, opts)` replaces the content of `el` (an element or id) with one responsive `<svg role="img" aria-label="<title>">` (viewBox 640×400, width 100%). Every chart has a title, axis labels, nice ticks and a legend. Axes and text use `currentColor`. The default palette has light and dark variants chosen by `prefers-color-scheme`.

- `line`: `series: [{x, y, name, color?, dash?, width?}]`, plus `xlog?`, `ylog?`, `xlim?`, `ylim?`, `vlines?: [{x, label?, color?}]`, `hlines?: [{y, label?, color?}]` and `shade?: [{x0, x1, color?, label?}]`. Non-finite points (and non-positive points on log axes) break the line.
- `scatter`: as `line`, with `series: [{x, y, name, color?, r?}]`.
- `hist`: `series: [{values, name, color?}]`, with `bins` as a count or an array of edges, `density?` and `vlines?`. Series are overlaid semi-transparently.
- `bar`: `categories: [...]` and `series: [{y, name, color?}]` (grouped bars).
- Helpers: `LAPlot.niceTicks(lo, hi, n?)`, `LAPlot.histogram(values, bins, density?)`, `LAPlot.formatTick(v)`, `LAPlot.svg(kind, opts)` (the SVG as a string) and `LAPlot.palette`.

### `LARand` (rand.js)

`LARand.rng(seed)` returns a seeded generator (xoshiro128** seeded through splitmix32; string seeds are hashed). It has these methods:

- `uniform()`
- `normal()`: Box–Muller, with the second value cached
- `gamma(shape)`: Marsaglia–Tsang, with the boost for shape < 1
- `chisq(k)`
- `studentT(nu)`
- `unitT(nu)`: t rescaled to variance 1; needs nu > 2

Helpers: `LARand.quantile(arr, p)`, `mean`, `sd` (sample, n − 1), `lgamma`, `normPdf`, `tPdf(x, nu)` and `unitTPdf(x, nu)`.

## Files and tests

```text
extension.json   canvas + action declarations (request-driven activation)
extension.mjs    SDK wiring only (@microsoft/copilot-sdk/extension)
instances.mjs    per-instance server lifecycle and actions
server.mjs       HTTP routes, SSE
storage.mjs      state files, atomic writes, validation on read
validate.mjs     input, path and state-shape validation
assets/          companion.js, plot.js, rand.js, base.css
demo/            demo.companion.html
test/            node --test suites (the SDK is replaced by a fake via a module loader hook)
```

Run the tests with Node 22 or newer from this directory:

```bash
node --test test/*.test.mjs
```
