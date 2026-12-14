/* LA: runtime for lesson companion pages (*.companion.html). Plain browser script, no dependencies.
 *
 *   LA.ready                      Promise resolved once saved learner state is loaded (never rejects).
 *   LA.get(panel, key, dflt)      Saved value, or dflt.
 *   LA.set(panel, key, value)     Saves a number | string | boolean (debounced 300 ms PUT /_la/state).
 *   LA.status(msg)                Announces msg in an aria-live="polite" region.
 *   LA.onFocus(fn)                Replaces the focus handler: fn(panelId, element|null). Default: LA.focusPanel.
 *   LA.focusPanel(id)             Scrolls to #id, adds class la-focus and announces it.
 *   LA.slider / select / checkbox / button   Accessible controls bound to saved state (see README).
 *
 * Panel ids and keys match ^[A-Za-z][\w-]{0,63}$. Without the companion server (for example a file://
 * page or another static server) state lives in memory only and nothing throws.
 */
(function (root) {
	'use strict';

	var ID_RE = /^[A-Za-z][\w-]{0,63}$/;
	var SAVE_DELAY_MS = 300;
	var doc = root.document;
	var panels = {};
	var dirty = {};
	var hasDirty = false;
	var saveTimer = null;
	var online = false;
	var loading = true;
	var focusHandler = null;
	var statusEl = null;
	var events = null;
	var reconnectDelay = 1000;
	var idCounter = 0;

	function checkId(what, value) {
		if (typeof value !== 'string' || !ID_RE.test(value)) {
			throw new TypeError('LA: ' + what + ' must match ^[A-Za-z][\\w-]{0,63}$, got ' + JSON.stringify(value));
		}
	}

	function validValue(value) {
		return (typeof value === 'number' && Number.isFinite(value)) || typeof value === 'boolean'
			|| (typeof value === 'string' && value.length <= 256);
	}

	function canUseServer() {
		// file:// pages and hosts without fetch run in memory-only mode.
		return !!(root.location && /^https?:$/.test(root.location.protocol) && typeof root.fetch === 'function');
	}

	function whenDomReady(fn) {
		if (!doc || doc.readyState !== 'loading') {
			fn();
		} else {
			doc.addEventListener('DOMContentLoaded', fn, { once: true });
		}
	}

	function status(msg) {
		if (!doc) {
			return;
		}
		if (!statusEl || !statusEl.isConnected) {
			statusEl = doc.getElementById('la-status');
			if (!statusEl) {
				statusEl = doc.createElement('div');
				statusEl.id = 'la-status';
				statusEl.className = 'la-sr-only';
				statusEl.setAttribute('role', 'status');
				statusEl.setAttribute('aria-live', 'polite');
				(doc.body || doc.documentElement).appendChild(statusEl);
			}
		}
		// Clearing first makes screen readers repeat an identical message.
		statusEl.textContent = '';
		var text = String(msg);
		root.setTimeout(function () { statusEl.textContent = text; }, 30);
	}

	function loadState() {
		if (!canUseServer()) {
			loading = false;
			return Promise.resolve(panels);
		}
		return root.fetch('/_la/state', { cache: 'no-store', headers: { Accept: 'application/json' } })
			.then(function (res) {
				if (!res.ok) {
					throw new Error('HTTP ' + res.status);
				}
				return res.json();
			})
			.then(function (body) {
				online = true;
				loading = false;
				if (body && body.panels && typeof body.panels === 'object') {
					for (var p in body.panels) {
						if (Object.prototype.hasOwnProperty.call(body.panels, p) && !Object.prototype.hasOwnProperty.call(panels, p)) {
							panels[p] = body.panels[p];
						} else if (Object.prototype.hasOwnProperty.call(body.panels, p)) {
							// Keep values set before the state arrived.
							for (var k in body.panels[p]) {
								if (!Object.prototype.hasOwnProperty.call(panels[p], k)) {
									panels[p][k] = body.panels[p][k];
								}
							}
						}
					}
				}
				connectEvents();
				if (hasDirty) {
					flush(false);
				}
				return panels;
			})
			.catch(function (err) {
				online = false;
				loading = false;
				dirty = {};
				hasDirty = false;
				status('Settings will not be saved: ' + (err && err.message ? err.message : 'no companion server'));
				return panels;
			});
	}

	function flush(useKeepalive) {
		if (saveTimer !== null) {
			root.clearTimeout(saveTimer);
			saveTimer = null;
		}
		if (!online || !hasDirty) {
			return Promise.resolve();
		}
		var body = JSON.stringify({ panels: dirty });
		var sent = dirty;
		dirty = {};
		hasDirty = false;
		return root.fetch('/_la/state', {
			method: 'PUT',
			headers: { 'Content-Type': 'application/json' },
			body: body,
			keepalive: !!useKeepalive && body.length < 60000
		}).then(function (res) {
			if (!res.ok) {
				return res.json().catch(function () { return null; }).then(function (j) {
					throw new Error(j && j.error ? j.error.message : 'HTTP ' + res.status);
				});
			}
		}).catch(function (err) {
			// Requeue unless newer values arrived meanwhile.
			for (var p in sent) {
				for (var k in sent[p]) {
					if (!dirty[p] || !Object.prototype.hasOwnProperty.call(dirty[p], k)) {
						(dirty[p] = dirty[p] || {})[k] = sent[p][k];
						hasDirty = true;
					}
				}
			}
			status('Could not save settings: ' + (err && err.message ? err.message : err));
		});
	}

	function get(panel, key, dflt) {
		var values = Object.prototype.hasOwnProperty.call(panels, panel) ? panels[panel] : null;
		return values && Object.prototype.hasOwnProperty.call(values, key) ? values[key] : dflt;
	}

	function set(panel, key, value) {
		checkId('panel', panel);
		checkId('key', key);
		if (!validValue(value)) {
			throw new TypeError('LA.set: value must be a finite number, a boolean or a string of at most 256 characters');
		}
		if (!Object.prototype.hasOwnProperty.call(panels, panel)) {
			panels[panel] = {};
		}
		panels[panel][key] = value;
		if (!online && !loading) {
			return;
		}
		(dirty[panel] = dirty[panel] || {})[key] = value;
		hasDirty = true;
		if (loading) {
			return;
		}
		if (saveTimer !== null) {
			root.clearTimeout(saveTimer);
		}
		saveTimer = root.setTimeout(function () { flush(false); }, SAVE_DELAY_MS);
	}

	function prefersReducedMotion() {
		return !!(root.matchMedia && root.matchMedia('(prefers-reduced-motion: reduce)').matches);
	}

	function panelName(el) {
		var heading = el.querySelector('h1, h2, h3, h4, h5, h6');
		return (heading && heading.textContent.trim()) || el.getAttribute('aria-label') || el.id;
	}

	function focusPanel(id) {
		var el = doc && doc.getElementById(id);
		if (!el) {
			status('Panel ' + id + ' was not found on this page.');
			return null;
		}
		el.scrollIntoView({ behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'start' });
		el.classList.remove('la-focus');
		void el.offsetWidth;
		el.classList.add('la-focus');
		if (!el.hasAttribute('tabindex')) {
			el.setAttribute('tabindex', '-1');
		}
		el.focus({ preventScroll: true });
		root.setTimeout(function () { el.classList.remove('la-focus'); }, 2600);
		status('Showing panel: ' + panelName(el));
		return el;
	}

	function handleFocus(id) {
		if (typeof id !== 'string' || !ID_RE.test(id)) {
			return;
		}
		if (focusHandler) {
			focusHandler(id, doc ? doc.getElementById(id) : null);
		} else {
			focusPanel(id);
		}
	}

	function connectEvents() {
		if (!canUseServer() || typeof root.EventSource !== 'function' || events) {
			return;
		}
		events = new root.EventSource('/_la/events');
		events.addEventListener('open', function () { reconnectDelay = 1000; });
		events.addEventListener('focus', function (ev) {
			try {
				var data = JSON.parse(ev.data);
				whenDomReady(function () { handleFocus(data && data.panel); });
			} catch (e) { /* ignore malformed event */ }
		});
		events.addEventListener('reload', function () {
			flush(true).then(function () { root.location.reload(); });
		});
		events.addEventListener('error', function () {
			// EventSource retries by itself while CONNECTING; reconnect manually once it gives up.
			if (events && events.readyState === 2) {
				events = null;
				root.setTimeout(connectEvents, reconnectDelay);
				reconnectDelay = Math.min(reconnectDelay * 2, 30000);
			}
		});
	}

	function resolveParent(parent, panel) {
		if (parent && typeof parent === 'object' && parent.appendChild) {
			return parent;
		}
		if (typeof parent === 'string') {
			var byId = doc.getElementById(parent);
			if (byId) {
				return byId;
			}
		}
		var section = panel ? doc.getElementById(panel) : null;
		if (section) {
			return section.querySelector('.la-controls') || section;
		}
		return doc.body;
	}

	function controlId(panel, key) {
		var base = 'la-' + (panel || 'x') + '-' + (key || 'c' + (++idCounter));
		var id = base;
		var n = 1;
		while (doc.getElementById(id)) {
			id = base + '-' + (++n);
		}
		return id;
	}

	function el(tag, attrs, text) {
		var node = doc.createElement(tag);
		for (var name in attrs) {
			if (Object.prototype.hasOwnProperty.call(attrs, name) && attrs[name] !== undefined && attrs[name] !== null) {
				node.setAttribute(name, String(attrs[name]));
			}
		}
		if (text !== undefined) {
			node.textContent = String(text);
		}
		return node;
	}

	function bound(opts) {
		checkId('panel', opts.panel);
		checkId('key', opts.key);
	}

	/** Re-applies a saved value that arrives after a control was created (unless the learner already moved it). */
	function applyWhenReady(opts, touched, apply) {
		readyPromise.then(function () {
			if (!touched()) {
				var saved = get(opts.panel, opts.key, undefined);
				if (saved !== undefined) {
					apply(saved);
				}
			}
		});
	}

	function slider(opts) {
		bound(opts);
		var min = Number(opts.min), max = Number(opts.max);
		var step = opts.step === undefined ? 'any' : Number(opts.step);
		if (!(Number.isFinite(min) && Number.isFinite(max) && min < max)) {
			throw new RangeError('LA.slider: need finite min < max');
		}
		var format = typeof opts.format === 'function' ? opts.format : function (v) { return String(v); };
		var id = controlId(opts.panel, opts.key);
		var wrap = el('div', { class: 'la-control la-slider' });
		var label = el('label', { for: id }, opts.label || opts.key);
		var input = el('input', { type: 'range', id: id, min: min, max: max, step: step, name: opts.key });
		var output = el('output', { for: id, 'aria-hidden': 'true' });
		wrap.appendChild(label);
		wrap.appendChild(input);
		wrap.appendChild(output);
		resolveParent(opts.parent, opts.panel).appendChild(wrap);
		var touched = false;

		function clamp(v) {
			v = Number(v);
			return Number.isFinite(v) && v >= min && v <= max ? v : null;
		}

		function show(v) {
			input.value = String(v);
			var text = format(Number(input.value));
			output.textContent = text;
			input.setAttribute('aria-valuetext', text);
			return Number(input.value);
		}

		function fire(v) {
			if (typeof opts.onInput === 'function') {
				opts.onInput(v);
			}
		}

		var initial = clamp(get(opts.panel, opts.key, undefined));
		if (initial === null) {
			initial = clamp(opts.value);
		}
		if (initial === null) {
			initial = min;
		}
		fire(show(initial));
		input.addEventListener('input', function () {
			touched = true;
			var v = show(input.value);
			set(opts.panel, opts.key, v);
			fire(v);
		});
		applyWhenReady(opts, function () { return touched; }, function (saved) {
			var v = clamp(saved);
			if (v !== null && v !== Number(input.value)) {
				fire(show(v));
			}
		});
		return {
			input: input,
			get: function () { return Number(input.value); },
			set: function (v) {
				var c = clamp(v);
				if (c === null) {
					throw new RangeError('LA.slider: value out of range');
				}
				touched = true;
				var shown = show(c);
				set(opts.panel, opts.key, shown);
				fire(shown);
			}
		};
	}

	function select(opts) {
		bound(opts);
		var options = Array.isArray(opts.options) ? opts.options : [];
		if (!options.length) {
			throw new RangeError('LA.select: options must be a non-empty array of {value, label}');
		}
		var id = controlId(opts.panel, opts.key);
		var wrap = el('div', { class: 'la-control la-select' });
		var label = el('label', { for: id }, opts.label || opts.key);
		var sel = el('select', { id: id, name: opts.key });
		options.forEach(function (o, i) {
			sel.appendChild(el('option', { value: String(i) }, o.label !== undefined ? o.label : o.value));
		});
		wrap.appendChild(label);
		wrap.appendChild(sel);
		resolveParent(opts.parent, opts.panel).appendChild(wrap);
		var touched = false;

		function indexOf(value) {
			for (var i = 0; i < options.length; i++) {
				if (options[i].value === value || String(options[i].value) === String(value)) {
					return i;
				}
			}
			return -1;
		}

		function fire() {
			if (typeof opts.onChange === 'function') {
				opts.onChange(options[Number(sel.value)].value);
			}
		}

		var idx = indexOf(get(opts.panel, opts.key, undefined));
		if (idx < 0) {
			idx = indexOf(opts.value);
		}
		sel.value = String(idx < 0 ? 0 : idx);
		fire();
		sel.addEventListener('change', function () {
			touched = true;
			set(opts.panel, opts.key, options[Number(sel.value)].value);
			fire();
		});
		applyWhenReady(opts, function () { return touched; }, function (saved) {
			var i = indexOf(saved);
			if (i >= 0 && String(i) !== sel.value) {
				sel.value = String(i);
				fire();
			}
		});
		return {
			select: sel,
			get: function () { return options[Number(sel.value)].value; },
			set: function (value) {
				var i = indexOf(value);
				if (i < 0) {
					throw new RangeError('LA.select: unknown option ' + value);
				}
				touched = true;
				sel.value = String(i);
				set(opts.panel, opts.key, options[i].value);
				fire();
			}
		};
	}

	function checkbox(opts) {
		bound(opts);
		var id = controlId(opts.panel, opts.key);
		var wrap = el('div', { class: 'la-control la-checkbox' });
		var input = el('input', { type: 'checkbox', id: id, name: opts.key });
		var label = el('label', { for: id }, opts.label || opts.key);
		wrap.appendChild(input);
		wrap.appendChild(label);
		resolveParent(opts.parent, opts.panel).appendChild(wrap);
		var touched = false;
		var dflt = opts.checked !== undefined ? opts.checked : opts.value;
		var saved = get(opts.panel, opts.key, undefined);
		input.checked = typeof saved === 'boolean' ? saved : !!dflt;

		function fire() {
			if (typeof opts.onChange === 'function') {
				opts.onChange(input.checked);
			}
		}

		fire();
		input.addEventListener('change', function () {
			touched = true;
			set(opts.panel, opts.key, input.checked);
			fire();
		});
		applyWhenReady(opts, function () { return touched; }, function (v) {
			if (typeof v === 'boolean' && v !== input.checked) {
				input.checked = v;
				fire();
			}
		});
		return {
			input: input,
			get: function () { return input.checked; },
			set: function (v) {
				touched = true;
				input.checked = !!v;
				set(opts.panel, opts.key, input.checked);
				fire();
			}
		};
	}

	function button(opts) {
		var b = el('button', { type: 'button', class: 'la-button' }, opts.label || 'Run');
		if (typeof opts.onClick === 'function') {
			b.addEventListener('click', opts.onClick);
		}
		resolveParent(opts.parent, opts.panel).appendChild(b);
		return b;
	}

	var readyPromise = loadState();

	if (root.addEventListener) {
		root.addEventListener('pagehide', function () { flush(true); });
		root.addEventListener('visibilitychange', function () {
			if (doc && doc.visibilityState === 'hidden') {
				flush(true);
			}
		});
	}

	root.LA = {
		ready: readyPromise,
		get: get,
		set: set,
		status: status,
		flush: function () { return flush(false); },
		onFocus: function (fn) { focusHandler = typeof fn === 'function' ? fn : null; },
		focusPanel: focusPanel,
		slider: slider,
		select: select,
		checkbox: checkbox,
		button: button,
		isSaving: function () { return online; }
	};
})(typeof globalThis !== 'undefined' ? globalThis : this);
