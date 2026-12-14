/* LAPlot: dependency-free responsive SVG charts for lesson companions.
 * Plain browser script. Exposes the global `LAPlot`.
 *
 *   LAPlot.line(el, {title, xlabel, ylabel, series: [{x, y, name, color?, dash?, width?}],
 *                    xlog?, ylog?, xlim?, ylim?, vlines?, hlines?, shade?})
 *   LAPlot.scatter(el, {..., series: [{x, y, name, color?, r?}]})
 *   LAPlot.hist(el, {title, xlabel, ylabel, series: [{values, name, color?}], bins, density?, vlines?})
 *   LAPlot.bar(el, {title, xlabel, ylabel, categories, series: [{y, name, color?}]})
 *
 * `el` is an element or an element id. Each call replaces the element's content with one
 * <svg role="img" aria-label="<title>"> that scales to the container width (viewBox 640×400).
 * Axes and text use currentColor; series colors come from a palette with light and dark variants
 * (prefers-color-scheme) unless a series sets `color`.
 */
(function (root) {
	'use strict';

	var W = 640;
	var H = 400;
	var CHAR_W = 6.6;
	var LIGHT = ['#1f6fd1', '#d95f02', '#1b9e77', '#c2185b', '#7b5cd6', '#8c6d1f', '#0089a0', '#5f6b7a'];
	var DARK = ['#6cb6ff', '#ffa657', '#56d4a0', '#ff7eb6', '#b197fc', '#e3b341', '#4dd0e1', '#adbac7'];
	var uid = 0;

	function paletteCss() {
		var light = '', dark = '';
		for (var i = 0; i < LIGHT.length; i++) {
			light += '.la-plot .la-s' + i + '{color:' + LIGHT[i] + '}';
			dark += '.la-plot .la-s' + i + '{color:' + DARK[i] + '}';
		}
		return light + '@media (prefers-color-scheme: dark){' + dark + '}';
	}

	function esc(value) {
		return String(value).replace(/[&<>"']/g, function (ch) {
			return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch];
		});
	}

	var COLOR_RE = /^(#[0-9a-fA-F]{3,8}|[a-zA-Z]{3,30}|(rgb|rgba|hsl|hsla)\([\d\s.,%+-]{1,60}\)|var\(--[\w-]{1,60}\))$/;

	function colorStyle(color) {
		return typeof color === 'string' && COLOR_RE.test(color) ? ' style="color:' + esc(color) + '"' : '';
	}

	function seriesClass(i) {
		return 'la-s' + (i % LIGHT.length);
	}

	function num(v) {
		return Math.round(v * 100) / 100;
	}

	function stepDecimals(step) {
		for (var d = 0; d < 12; d++) {
			var scaled = step * Math.pow(10, d);
			if (Math.abs(scaled - Math.round(scaled)) < 1e-9 * Math.max(1, scaled)) {
				return d;
			}
		}
		return 12;
	}

	/**
	 * "Nice" linear ticks covering [min, max]: steps of 1, 2 or 5 × 10^k, about `count` intervals.
	 * Returns {ticks, step, min, max} where min/max are the outermost ticks (the extended domain).
	 */
	function niceTicks(min, max, count) {
		count = count || 6;
		if (!Number.isFinite(min) || !Number.isFinite(max)) {
			return { ticks: [], step: NaN, min: min, max: max };
		}
		if (min > max) {
			var t = min; min = max; max = t;
		}
		if (min === max) {
			var pad = min === 0 ? 1 : Math.abs(min) * 0.5;
			min -= pad;
			max += pad;
		}
		var raw = (max - min) / count;
		var mag = Math.pow(10, Math.floor(Math.log10(raw)));
		var norm = raw / mag;
		var step = (norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 5 ? 5 : 10) * mag;
		var decimals = stepDecimals(step);
		var lo = Math.floor(min / step + 1e-9) * step;
		var hi = Math.ceil(max / step - 1e-9) * step;
		var ticks = [];
		var n = Math.round((hi - lo) / step);
		for (var i = 0; i <= n; i++) {
			ticks.push(Number((lo + i * step).toFixed(Math.min(decimals, 20))));
		}
		return { ticks: ticks, step: step, min: ticks[0], max: ticks[ticks.length - 1] };
	}

	/** Tick label for value v on a grid with spacing `step`. */
	function formatTick(v, step) {
		if (v === 0) {
			return '0';
		}
		var a = Math.abs(v);
		if (a >= 1e6 || a < 1e-4) {
			return v.toExponential(Math.min(3, Math.max(0, stepDecimals(step / Math.pow(10, Math.floor(Math.log10(a))))))).replace('e+', 'e');
		}
		return v.toFixed(Number.isFinite(step) ? Math.min(stepDecimals(step), 10) : 2);
	}

	/** Ticks for a log axis over positive [min, max]: powers of ten, or nice linear ticks inside one decade. */
	function logTicks(min, max) {
		var lo = Math.floor(Math.log10(min) + 1e-9);
		var hi = Math.ceil(Math.log10(max) - 1e-9);
		if (hi - lo < 1) {
			var inner = niceTicks(min, max, 4);
			return {
				ticks: inner.ticks.filter(function (v) { return v >= min && v <= max && v > 0; }),
				labels: null, step: inner.step, min: min, max: max
			};
		}
		var every = Math.max(1, Math.ceil((hi - lo) / 8));
		var ticks = [];
		for (var k = lo; k <= hi; k += every) {
			ticks.push(Math.pow(10, k));
		}
		return {
			ticks: ticks,
			labels: ticks.map(function (v) {
				var e = Math.round(Math.log10(v));
				return e >= -3 && e <= 4 ? String(Number(v.toFixed(Math.max(0, -e)))) : '1e' + e;
			}),
			step: NaN, min: Math.pow(10, lo), max: Math.pow(10, hi)
		};
	}

	function finite(arr, positive) {
		var out = [];
		if (!arr) {
			return out;
		}
		for (var i = 0; i < arr.length; i++) {
			var v = arr[i];
			if (typeof v === 'number' && Number.isFinite(v) && (!positive || v > 0)) {
				out.push(v);
			}
		}
		return out;
	}

	function extent(values) {
		var lo = Infinity, hi = -Infinity;
		for (var i = 0; i < values.length; i++) {
			if (values[i] < lo) { lo = values[i]; }
			if (values[i] > hi) { hi = values[i]; }
		}
		return lo <= hi ? [lo, hi] : null;
	}

	function validLim(lim, positive) {
		return Array.isArray(lim) && lim.length === 2 && Number.isFinite(lim[0]) && Number.isFinite(lim[1])
			&& lim[0] < lim[1] && (!positive || lim[0] > 0);
	}

	/**
	 * Axis model: {domain:[lo,hi], ticks, labels, log}.
	 * mode 'tight' keeps the data range, 'nice' extends to the outer ticks.
	 */
	function makeAxis(values, lim, log, mode, includeZero) {
		if (validLim(lim, log)) {
			var t = log ? logTicks(lim[0], lim[1]) : niceTicks(lim[0], lim[1]);
			return finishAxis([lim[0], lim[1]], t, log);
		}
		var data = finite(values, log);
		if (includeZero && !log) {
			data.push(0);
		}
		var e = extent(data) || (log ? [1, 10] : [0, 1]);
		if (log) {
			if (e[0] === e[1]) {
				e = [e[0] / 10, e[1] * 10];
			}
			var lt = logTicks(e[0], e[1]);
			return finishAxis(mode === 'nice' && lt.labels ? [lt.min, lt.max] : e, lt, true);
		}
		var nt = niceTicks(e[0], e[1]);
		var domain = mode === 'nice' || e[0] === e[1] ? [nt.min, nt.max] : e;
		return finishAxis(domain, nt, false);
	}

	function finishAxis(domain, t, log) {
		var span = domain[1] - domain[0];
		var ticks = [], labels = [];
		for (var i = 0; i < t.ticks.length; i++) {
			var v = t.ticks[i];
			if (v >= domain[0] - 1e-9 * span && v <= domain[1] + 1e-9 * span) {
				ticks.push(v);
				labels.push(t.labels ? t.labels[i] : formatTick(v, t.step));
			}
		}
		return { domain: domain, ticks: ticks, labels: labels, log: log };
	}

	function scaleFn(axis, a, b) {
		var lo = axis.log ? Math.log10(axis.domain[0]) : axis.domain[0];
		var hi = axis.log ? Math.log10(axis.domain[1]) : axis.domain[1];
		var k = (b - a) / (hi - lo || 1);
		var limit = 10 * Math.max(W, H);
		return function (v) {
			if (axis.log) {
				if (!(v > 0)) {
					return NaN;
				}
				v = Math.log10(v);
			}
			var px = a + (v - lo) * k;
			return px > limit ? limit : px < -limit ? -limit : px;
		};
	}

	function textWidth(s) {
		return String(s).length * CHAR_W;
	}

	/** Lays out title, legend, margins and plot rectangle. */
	function frame(opts, yLabels, legendItems) {
		var top = opts.title ? 34 : 12;
		var legend = [];
		if (legendItems.length) {
			var x = 0, row = 0, maxW = W - 80;
			for (var i = 0; i < legendItems.length; i++) {
				var w = 30 + textWidth(legendItems[i].name);
				if (x > 0 && x + w > maxW) {
					row++;
					x = 0;
				}
				legend.push({ item: legendItems[i], x: x, row: row });
				x += w + 12;
			}
			top += (row + 1) * 18 + 4;
		}
		var yLabelW = 0;
		for (var j = 0; j < yLabels.length; j++) {
			yLabelW = Math.max(yLabelW, textWidth(yLabels[j]));
		}
		var left = Math.max(40, 14 + yLabelW + (opts.ylabel ? 20 : 0));
		var bottom = 30 + (opts.xlabel ? 20 : 0);
		return { left: left, right: W - 16, top: top, bottom: H - bottom, legend: legend };
	}

	function open(opts, f) {
		var title = opts.title ? String(opts.title) : 'Chart';
		var clip = 'la-clip-' + (++uid);
		var parts = [];
		parts.push('<svg xmlns="http://www.w3.org/2000/svg" class="la-plot" viewBox="0 0 ' + W + ' ' + H + '" width="100%"'
			+ ' preserveAspectRatio="xMidYMid meet" role="img" aria-label="' + esc(title) + '"'
			+ ' style="display:block;max-width:100%;height:auto;overflow:visible" font-family="inherit" font-size="12" fill="currentColor">');
		parts.push('<title>' + esc(title) + '</title>');
		parts.push('<style>' + paletteCss() + '</style>');
		parts.push('<defs><clipPath id="' + clip + '"><rect x="' + num(f.left) + '" y="' + num(f.top) + '" width="'
			+ num(f.right - f.left) + '" height="' + num(f.bottom - f.top) + '"/></clipPath></defs>');
		return { parts: parts, clip: clip };
	}

	function drawAxes(parts, f, xAxis, yAxis, sx, sy, xTickOverride) {
		var i;
		parts.push('<g stroke="currentColor" stroke-opacity="0.12" stroke-width="1">');
		for (i = 0; i < yAxis.ticks.length; i++) {
			var y = num(sy(yAxis.ticks[i]));
			parts.push('<line x1="' + num(f.left) + '" x2="' + num(f.right) + '" y1="' + y + '" y2="' + y + '"/>');
		}
		if (!xTickOverride) {
			for (i = 0; i < xAxis.ticks.length; i++) {
				var x = num(sx(xAxis.ticks[i]));
				parts.push('<line x1="' + x + '" x2="' + x + '" y1="' + num(f.top) + '" y2="' + num(f.bottom) + '"/>');
			}
		}
		parts.push('</g>');
		parts.push('<g stroke="currentColor" stroke-opacity="0.7" stroke-width="1" fill="none">'
			+ '<line x1="' + num(f.left) + '" x2="' + num(f.left) + '" y1="' + num(f.top) + '" y2="' + num(f.bottom) + '"/>'
			+ '<line x1="' + num(f.left) + '" x2="' + num(f.right) + '" y1="' + num(f.bottom) + '" y2="' + num(f.bottom) + '"/></g>');
		parts.push('<g fill="currentColor" fill-opacity="0.85">');
		for (i = 0; i < yAxis.ticks.length; i++) {
			parts.push('<text x="' + num(f.left - 6) + '" y="' + num(sy(yAxis.ticks[i]) + 4) + '" text-anchor="end">' + esc(yAxis.labels[i]) + '</text>');
		}
		var xt = xTickOverride || xAxis.ticks.map(function (v, k) { return { x: sx(v), label: xAxis.labels[k] }; });
		for (i = 0; i < xt.length; i++) {
			parts.push('<text x="' + num(xt[i].x) + '" y="' + num(f.bottom + 16) + '" text-anchor="middle">' + esc(xt[i].label) + '</text>');
		}
		parts.push('</g>');
	}

	function drawLabels(parts, opts, f) {
		if (opts.title) {
			parts.push('<text x="' + W / 2 + '" y="22" text-anchor="middle" font-size="15" font-weight="600">' + esc(opts.title) + '</text>');
		}
		if (opts.xlabel) {
			parts.push('<text x="' + num((f.left + f.right) / 2) + '" y="' + (H - 8) + '" text-anchor="middle">' + esc(opts.xlabel) + '</text>');
		}
		if (opts.ylabel) {
			var cy = num((f.top + f.bottom) / 2);
			parts.push('<text x="14" y="' + cy + '" text-anchor="middle" transform="rotate(-90 14 ' + cy + ')">' + esc(opts.ylabel) + '</text>');
		}
	}

	function dashArray(dash) {
		if (dash === true) {
			return '6 4';
		}
		if (typeof dash === 'string' && /^[\d\s.,]{1,40}$/.test(dash)) {
			return dash;
		}
		return null;
	}

	function drawLegend(parts, f) {
		if (!f.legend.length) {
			return;
		}
		var totalTop = f.top - (f.legend[f.legend.length - 1].row + 1) * 18 - 4;
		for (var i = 0; i < f.legend.length; i++) {
			var e = f.legend[i];
			var x = num(f.left + e.x);
			var y = num(totalTop + e.row * 18 + 12);
			var it = e.item;
			parts.push('<g class="' + seriesClass(it.index) + '"' + colorStyle(it.color) + '>');
			if (it.kind === 'line') {
				var dash = dashArray(it.dash);
				parts.push('<line x1="' + x + '" x2="' + num(x + 22) + '" y1="' + num(y - 4) + '" y2="' + num(y - 4) + '" stroke="currentColor" stroke-width="2.5"'
					+ (dash ? ' stroke-dasharray="' + esc(dash) + '"' : '') + '/>');
			} else if (it.kind === 'point') {
				parts.push('<circle cx="' + num(x + 11) + '" cy="' + num(y - 4) + '" r="4" fill="currentColor"/>');
			} else {
				parts.push('<rect x="' + num(x + 4) + '" y="' + num(y - 10) + '" width="14" height="12" fill="currentColor" fill-opacity="0.45" stroke="currentColor"/>');
			}
			parts.push('</g><text x="' + num(x + 28) + '" y="' + y + '">' + esc(it.name) + '</text>');
		}
	}

	function legendItems(series, kind) {
		var items = [];
		for (var i = 0; i < series.length; i++) {
			if (series[i] && series[i].name !== undefined && series[i].name !== null && series[i].name !== '') {
				items.push({ name: String(series[i].name), index: i, color: series[i].color, dash: series[i].dash, kind: kind });
			}
		}
		return items;
	}

	function drawGuides(parts, opts, f, sx, sy, clip) {
		var i, g, label;
		var shade = Array.isArray(opts.shade) ? opts.shade : [];
		var out = [];
		for (i = 0; i < shade.length; i++) {
			g = shade[i] || {};
			var a = sx(g.x0), b = sx(g.x1);
			if (!Number.isFinite(a) || !Number.isFinite(b)) {
				continue;
			}
			var lo = Math.max(f.left, Math.min(a, b)), hi = Math.min(f.right, Math.max(a, b));
			if (hi <= lo) {
				continue;
			}
			out.push('<g' + colorStyle(g.color) + '><rect x="' + num(lo) + '" y="' + num(f.top) + '" width="' + num(hi - lo) + '" height="' + num(f.bottom - f.top)
				+ '" fill="currentColor" fill-opacity="0.1"/>');
			if (g.label) {
				out.push('<text x="' + num(lo + 4) + '" y="' + num(f.bottom - 6) + '" font-size="11" fill="currentColor">' + esc(g.label) + '</text>');
			}
			out.push('</g>');
		}
		parts.push('<g clip-path="url(#' + clip + ')">' + out.join('') + '</g>');
		return function drawLines() {
			var lines = [];
			var vlines = Array.isArray(opts.vlines) ? opts.vlines : [];
			for (i = 0; i < vlines.length; i++) {
				g = vlines[i] || {};
				var x = sx(g.x);
				if (!Number.isFinite(x) || x < f.left - 0.5 || x > f.right + 0.5) {
					continue;
				}
				label = g.label ? '<text x="' + num(x + 4) + '" y="' + num(f.top + 12) + '" font-size="11" fill="currentColor">' + esc(g.label) + '</text>' : '';
				lines.push('<g' + colorStyle(g.color) + '><line x1="' + num(x) + '" x2="' + num(x) + '" y1="' + num(f.top) + '" y2="' + num(f.bottom)
					+ '" stroke="currentColor" stroke-opacity="0.75" stroke-width="1.5" stroke-dasharray="5 4"/>' + label + '</g>');
			}
			var hlines = Array.isArray(opts.hlines) ? opts.hlines : [];
			for (i = 0; i < hlines.length; i++) {
				g = hlines[i] || {};
				var y = sy(g.y);
				if (!Number.isFinite(y) || y < f.top - 0.5 || y > f.bottom + 0.5) {
					continue;
				}
				label = g.label ? '<text x="' + num(f.right - 4) + '" y="' + num(y - 4) + '" font-size="11" text-anchor="end" fill="currentColor">' + esc(g.label) + '</text>' : '';
				lines.push('<g' + colorStyle(g.color) + '><line x1="' + num(f.left) + '" x2="' + num(f.right) + '" y1="' + num(y) + '" y2="' + num(y)
					+ '" stroke="currentColor" stroke-opacity="0.75" stroke-width="1.5" stroke-dasharray="5 4"/>' + label + '</g>');
			}
			parts.push(lines.join(''));
		};
	}

	function seriesList(opts) {
		return Array.isArray(opts && opts.series) ? opts.series : [];
	}

	function xyChart(opts, kind) {
		opts = opts || {};
		var series = seriesList(opts);
		var xs = [], ys = [], i;
		for (i = 0; i < series.length; i++) {
			var s = series[i] || {};
			xs = xs.concat(finite(s.x, opts.xlog));
			ys = ys.concat(finite(s.y, opts.ylog));
		}
		if (!validLim(opts.xlim, opts.xlog) && Array.isArray(opts.vlines)) {
			xs = xs.concat(finite(opts.vlines.map(function (v) { return v && v.x; }), opts.xlog));
		}
		if (!validLim(opts.ylim, opts.ylog) && Array.isArray(opts.hlines)) {
			ys = ys.concat(finite(opts.hlines.map(function (v) { return v && v.y; }), opts.ylog));
		}
		var xAxis = makeAxis(xs, opts.xlim, !!opts.xlog, kind === 'line' ? 'tight' : 'nice');
		var yAxis = makeAxis(ys, opts.ylim, !!opts.ylog, 'nice');
		var f = frame(opts, yAxis.labels, legendItems(series, kind === 'line' ? 'line' : 'point'));
		var sx = scaleFn(xAxis, f.left, f.right);
		var sy = scaleFn(yAxis, f.bottom, f.top);
		var doc = open(opts, f);
		var parts = doc.parts;
		var drawLines = drawGuides(parts, opts, f, sx, sy, doc.clip);
		drawAxes(parts, f, xAxis, yAxis, sx, sy);
		parts.push('<g clip-path="url(#' + doc.clip + ')">');
		for (i = 0; i < series.length; i++) {
			var ser = series[i] || {};
			var x = ser.x || [], y = ser.y || [];
			var n = Math.min(x.length, y.length);
			parts.push('<g class="' + seriesClass(i) + '"' + colorStyle(ser.color) + '>');
			if (kind === 'line') {
				var d = '', pen = false;
				for (var k = 0; k < n; k++) {
					var px = sx(x[k]), py = sy(y[k]);
					if (typeof x[k] === 'number' && typeof y[k] === 'number' && Number.isFinite(px) && Number.isFinite(py) && Number.isFinite(x[k]) && Number.isFinite(y[k])) {
						d += (pen ? 'L' : 'M') + num(px) + ',' + num(py);
						pen = true;
					} else {
						pen = false;
					}
				}
				var dash = dashArray(ser.dash);
				var width = Number.isFinite(ser.width) && ser.width > 0 && ser.width <= 20 ? ser.width : 2;
				if (d) {
					parts.push('<path d="' + d + '" fill="none" stroke="currentColor" stroke-width="' + width + '" stroke-linejoin="round" stroke-linecap="round"'
						+ (dash ? ' stroke-dasharray="' + esc(dash) + '"' : '') + '/>');
				}
			} else {
				var r = Number.isFinite(ser.r) && ser.r > 0 && ser.r <= 30 ? ser.r : 3;
				for (var m = 0; m < n; m++) {
					var cx = sx(x[m]), cy = sy(y[m]);
					if (Number.isFinite(x[m]) && Number.isFinite(y[m]) && Number.isFinite(cx) && Number.isFinite(cy)) {
						parts.push('<circle cx="' + num(cx) + '" cy="' + num(cy) + '" r="' + r + '" fill="currentColor" fill-opacity="0.75"/>');
					}
				}
			}
			parts.push('</g>');
		}
		parts.push('</g>');
		drawLines();
		drawLabels(parts, opts, f);
		drawLegend(parts, f);
		parts.push('</svg>');
		return parts.join('');
	}

	/**
	 * Histogram of the finite values. `bins`: number of equal-width bins over [min, max] (default 30),
	 * or an ascending array of edges (values outside are dropped; the last bin includes its right edge).
	 * Returns {edges, counts, heights} with heights = counts / (n_in_range * width) when density is true.
	 */
	function histogram(values, bins, density) {
		var xs = finite(values);
		var edges;
		if (Array.isArray(bins)) {
			edges = finite(bins);
			if (edges.length < 2 || edges.length !== bins.length) {
				throw new RangeError('bin edges must be at least two finite numbers');
			}
			for (var i = 1; i < edges.length; i++) {
				if (!(edges[i] > edges[i - 1])) {
					throw new RangeError('bin edges must be strictly increasing');
				}
			}
		} else {
			var nb = Number.isFinite(bins) && bins >= 1 ? Math.floor(bins) : 30;
			var e = extent(xs) || [0, 1];
			if (e[0] === e[1]) {
				e = [e[0] - 0.5, e[1] + 0.5];
			}
			edges = [];
			for (var j = 0; j <= nb; j++) {
				edges.push(e[0] + (e[1] - e[0]) * j / nb);
			}
		}
		var counts = new Array(edges.length - 1).fill(0);
		var inRange = 0;
		var last = edges.length - 1;
		for (var k = 0; k < xs.length; k++) {
			var v = xs[k];
			if (v < edges[0] || v > edges[last]) {
				continue;
			}
			var lo = 0, hi = last;
			while (hi - lo > 1) {
				var mid = (lo + hi) >> 1;
				if (v >= edges[mid]) { lo = mid; } else { hi = mid; }
			}
			counts[lo]++;
			inRange++;
		}
		var heights = counts.map(function (c, b) {
			return density ? (inRange ? c / (inRange * (edges[b + 1] - edges[b])) : 0) : c;
		});
		return { edges: edges, counts: counts, heights: heights };
	}

	function histChart(opts) {
		opts = opts || {};
		var series = seriesList(opts);
		var all = [], i;
		for (i = 0; i < series.length; i++) {
			all = all.concat(finite(series[i] && series[i].values));
		}
		var edges = Array.isArray(opts.bins) ? opts.bins : histogram(all, opts.bins).edges;
		var hs = series.map(function (s) { return histogram((s && s.values) || [], edges, !!opts.density); });
		var maxH = 0;
		hs.forEach(function (h) { h.heights.forEach(function (v) { if (v > maxH) { maxH = v; } }); });
		var xAxis = makeAxis([edges[0], edges[edges.length - 1]], opts.xlim, false, 'tight');
		var yAxis = makeAxis([0, maxH || 1], opts.ylim, false, 'nice', true);
		var f = frame(opts, yAxis.labels, legendItems(series, 'box'));
		var sx = scaleFn(xAxis, f.left, f.right);
		var sy = scaleFn(yAxis, f.bottom, f.top);
		var doc = open(opts, f);
		var parts = doc.parts;
		var drawLines = drawGuides(parts, opts, f, sx, sy, doc.clip);
		drawAxes(parts, f, xAxis, yAxis, sx, sy);
		parts.push('<g clip-path="url(#' + doc.clip + ')">');
		for (i = 0; i < hs.length; i++) {
			parts.push('<g class="' + seriesClass(i) + '"' + colorStyle(series[i] && series[i].color) + ' fill="currentColor" fill-opacity="0.35" stroke="currentColor" stroke-opacity="0.9" stroke-width="1">');
			for (var b = 0; b < hs[i].heights.length; b++) {
				var x0 = sx(edges[b]), x1 = sx(edges[b + 1]), y = sy(hs[i].heights[b]), y0 = sy(0);
				if (hs[i].heights[b] > 0) {
					parts.push('<rect x="' + num(x0) + '" y="' + num(y) + '" width="' + num(Math.max(0, x1 - x0)) + '" height="' + num(Math.max(0, y0 - y)) + '"/>');
				}
			}
			parts.push('</g>');
		}
		parts.push('</g>');
		drawLines();
		drawLabels(parts, opts, f);
		drawLegend(parts, f);
		parts.push('</svg>');
		return parts.join('');
	}

	function barChart(opts) {
		opts = opts || {};
		var series = seriesList(opts);
		var cats = Array.isArray(opts.categories) ? opts.categories : [];
		var ys = [], i;
		for (i = 0; i < series.length; i++) {
			ys = ys.concat(finite(series[i] && series[i].y));
		}
		var yAxis = makeAxis(ys, opts.ylim, false, 'nice', true);
		var f = frame(opts, yAxis.labels, legendItems(series, 'box'));
		var sy = scaleFn(yAxis, f.bottom, f.top);
		var band = (f.right - f.left) / Math.max(1, cats.length);
		var inner = band * 0.8 / Math.max(1, series.length);
		var doc = open(opts, f);
		var parts = doc.parts;
		var xTicks = cats.map(function (c, k) { return { x: f.left + band * (k + 0.5), label: c }; });
		drawAxes(parts, f, { ticks: [], labels: [] }, yAxis, null, sy, xTicks);
		parts.push('<g clip-path="url(#' + doc.clip + ')">');
		var y0 = sy(0);
		for (i = 0; i < series.length; i++) {
			var ser = series[i] || {};
			parts.push('<g class="' + seriesClass(i) + '"' + colorStyle(ser.color) + ' fill="currentColor" fill-opacity="0.8">');
			for (var k = 0; k < cats.length; k++) {
				var v = ser.y && ser.y[k];
				if (!Number.isFinite(v)) {
					continue;
				}
				var y = sy(v);
				parts.push('<rect x="' + num(f.left + band * k + band * 0.1 + inner * i) + '" y="' + num(Math.min(y, y0)) + '" width="' + num(inner)
					+ '" height="' + num(Math.abs(y0 - y)) + '"><title>' + esc(cats[k]) + ': ' + esc(v) + '</title></rect>');
			}
			parts.push('</g>');
		}
		parts.push('</g>');
		drawLabels(parts, opts, f);
		drawLegend(parts, f);
		parts.push('</svg>');
		return parts.join('');
	}

	var builders = {
		line: function (o) { return xyChart(o, 'line'); },
		scatter: function (o) { return xyChart(o, 'scatter'); },
		hist: histChart,
		bar: barChart
	};

	function target(el) {
		if (typeof el === 'string') {
			var found = root.document && root.document.getElementById(el);
			if (!found) {
				throw new Error('LAPlot: no element with id ' + el);
			}
			return found;
		}
		if (!el) {
			throw new Error('LAPlot: missing container element');
		}
		return el;
	}

	function renderer(kind) {
		return function (el, opts) {
			var node = target(el);
			node.innerHTML = builders[kind](opts);
			return node;
		};
	}

	root.LAPlot = {
		line: renderer('line'),
		scatter: renderer('scatter'),
		hist: renderer('hist'),
		bar: renderer('bar'),
		/** SVG markup without touching the DOM: LAPlot.svg('line', opts). */
		svg: function (kind, opts) {
			if (!Object.prototype.hasOwnProperty.call(builders, kind)) {
				throw new Error('LAPlot: unknown chart kind ' + kind);
			}
			return builders[kind](opts);
		},
		histogram: histogram,
		niceTicks: niceTicks,
		formatTick: formatTick,
		palette: { light: LIGHT.slice(), dark: DARK.slice() }
	};
})(typeof globalThis !== 'undefined' ? globalThis : this);
