import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { describe, test } from 'node:test';
import vm from 'node:vm';
import { EXT_DIR } from './helpers.mjs';

/** Copies a cross-realm array into this realm for deepEqual. */
const plain = a => Array.from(a);

/** Evaluates browser scripts in a bare context (no DOM) and returns its globals. */
function load(...names) {
	const ctx = vm.createContext({});
	for (const name of names) {
		vm.runInContext(readFileSync(path.join(EXT_DIR, 'assets', name), 'utf8'), ctx, { filename: name });
	}
	return ctx;
}

describe('rand.js', () => {
	const { LARand } = load('rand.js');

	test('same seed gives the same stream; uniforms lie in (0, 1)', () => {
		const a = LARand.rng(7), b = LARand.rng(7), c = LARand.rng(8);
		const sa = Array.from({ length: 5 }, () => a.uniform());
		assert.deepEqual(sa, Array.from({ length: 5 }, () => b.uniform()));
		assert.notDeepEqual(sa, Array.from({ length: 5 }, () => c.uniform()));
		const r = LARand.rng('lesson');
		for (let i = 0; i < 100000; i++) {
			const u = r.uniform();
			assert.ok(u > 0 && u < 1);
		}
	});

	test('moments: normal, gamma (shape < 1 and > 1), chi-square, unit t', () => {
		const n = 200000;
		const r = LARand.rng(2024);
		const draw = f => Array.from({ length: n }, f);
		const z = draw(() => r.normal());
		assert.ok(Math.abs(LARand.mean(z)) < 0.01);
		assert.ok(Math.abs(LARand.sd(z) - 1) < 0.01);
		for (const shape of [0.3, 1, 3.5]) {
			const g = draw(() => r.gamma(shape));
			assert.ok(Math.abs(LARand.mean(g) / shape - 1) < 0.02, `gamma(${shape}) mean`);
			assert.ok(Math.abs(LARand.sd(g) ** 2 / shape - 1) < 0.05, `gamma(${shape}) variance`);
		}
		const q = draw(() => r.chisq(4));
		assert.ok(Math.abs(LARand.mean(q) - 4) < 0.05);
		const t = draw(() => r.unitT(5));
		const variance = LARand.sd(t) ** 2;
		assert.ok(Math.abs(variance - 1) < 0.05, `unitT(5) sample variance ${variance}`);
		assert.throws(() => r.unitT(2), { name: 'RangeError' });
		assert.throws(() => r.gamma(0), { name: 'RangeError' });
	});

	test('quantile, mean and sd helpers', () => {
		assert.equal(LARand.quantile([3, 1, 2, NaN], 0.5), 2);
		assert.equal(LARand.quantile([1, 2, 3, 4], 0.25), 1.75);
		assert.equal(LARand.quantile([5], 0.9), 5);
		assert.ok(Number.isNaN(LARand.quantile([], 0.5)));
		assert.equal(LARand.mean([1, 2, 3, Infinity]), 2);
		assert.equal(LARand.sd([2, 4, 4, 4, 5, 5, 7, 9]), Math.sqrt(32 / 7));
	});

	test('densities: unit-variance t integrates to 1 with variance 1', () => {
		assert.ok(Math.abs(LARand.lgamma(5) - Math.log(24)) < 1e-12);
		assert.ok(Math.abs(LARand.lgamma(0.5) - 0.5 * Math.log(Math.PI)) < 1e-12);
		let mass = 0, second = 0;
		const h = 0.001;
		for (let x = -400; x <= 400; x += h) {
			const p = LARand.unitTPdf(x, 6);
			mass += p * h;
			second += x * x * p * h;
		}
		assert.ok(Math.abs(mass - 1) < 1e-4, `mass ${mass}`);
		assert.ok(Math.abs(second - 1) < 2e-3, `variance ${second}`);
	});
});

describe('plot.js', () => {
	const { LAPlot } = load('plot.js');

	test('niceTicks covers the range with 1/2/5 steps', () => {
		assert.deepEqual(plain(LAPlot.niceTicks(0, 1).ticks), [0, 0.2, 0.4, 0.6, 0.8, 1]);
		assert.deepEqual(plain(LAPlot.niceTicks(-3.2, 7.9).ticks), [-4, -2, 0, 2, 4, 6, 8]);
		assert.deepEqual(plain(LAPlot.niceTicks(0.001, 0.0042).ticks), [0.001, 0.002, 0.003, 0.004, 0.005]);
		const flat = LAPlot.niceTicks(5, 5);
		assert.ok(flat.min < 5 && flat.max > 5);
		assert.deepEqual(plain(LAPlot.niceTicks(NaN, 1).ticks), []);
	});

	test('line chart: accessible SVG, escaped text, broken at non-finite points', () => {
		const el = { innerHTML: 'old' };
		LAPlot.line(el, {
			title: 'a < b & "c"', xlabel: 'x', ylabel: 'y',
			series: [{ x: [0, 1, 2, 3, 4], y: [0, 1, NaN, 3, 4], name: '<s>' }],
			vlines: [{ x: 2, label: 'v' }], shade: [{ x0: 1, x1: 2, label: 'band' }],
		});
		const svg = el.innerHTML;
		assert.match(svg, /^<svg [^>]*role="img"[^>]*aria-label="a &lt; b &amp; &quot;c&quot;"/);
		assert.match(svg, /viewBox="0 0 640 400" width="100%"/);
		assert.ok(!svg.includes('<s>'));
		const d = svg.match(/<path d="([^"]+)"/)[1];
		assert.equal((d.match(/M/g) || []).length, 2);
		assert.match(svg, />band</);
		LAPlot.line(el, { title: 'second', series: [] });
		assert.ok(!el.innerHTML.includes('band'), 're-render replaces content');
	});

	test('log axes drop non-positive values; scatter, hist and bar render', () => {
		const svg = LAPlot.svg('line', { title: 'log', xlog: true, ylog: true, series: [{ x: [0, 1, 10, 100], y: [1, 0.1, 0.01, -1] }] });
		assert.equal((svg.match(/<path d="([^"]+)"/)[1].match(/L/g) || []).length, 1);
		assert.match(LAPlot.svg('scatter', { title: 's', series: [{ x: [1, 2], y: [3, 4], name: 'p', r: 4 }] }), /<circle[^>]*r="4"/);
		const h = LAPlot.histogram([0, 0.5, 1, 1, 2, 5], [0, 1, 2]);
		assert.deepEqual(plain(h.counts), [2, 3]);
		const dens = LAPlot.histogram([0, 0.5, 1, 1.5], [0, 1, 2], true);
		assert.deepEqual(plain(dens.heights), [0.5, 0.5]);
		assert.match(LAPlot.svg('hist', { title: 'h', series: [{ values: [1, 2, 2, 3], name: 'a' }, { values: [2, 3, 3], name: 'b' }], bins: 3, density: true }), /<rect/);
		const bar = LAPlot.svg('bar', { title: 'b', categories: ['x<y', 'z'], series: [{ y: [1, -2], name: 'n' }] });
		assert.match(bar, />x&lt;y</);
		assert.throws(() => LAPlot.svg('pie', {}));
	});
});
