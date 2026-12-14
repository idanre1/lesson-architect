/* LARand: seeded random numbers and small statistics helpers for lesson companions.
 * Plain browser script, no dependencies. Exposes the global `LARand`.
 *
 *   const r = LARand.rng(42);
 *   r.uniform();      // (0, 1), 53-bit resolution
 *   r.normal();       // N(0, 1), Box–Muller with the second value cached
 *   r.gamma(shape);   // Gamma(shape, scale 1), Marsaglia–Tsang (2000) with the shape < 1 boost
 *   r.chisq(k);       // chi-square with k degrees of freedom = 2 * Gamma(k / 2)
 *   r.studentT(nu);   // Student t: normal / sqrt(chisq(nu) / nu)
 *   r.unitT(nu);      // Student t rescaled to unit variance, needs nu > 2
 *
 * Generator: xoshiro128** (Blackman & Vigna) seeded through splitmix32. Same seed, same sequence.
 */
(function (root) {
	'use strict';

	var TWO_POW_53 = 9007199254740992;
	var TWO_POW_26 = 67108864;

	function splitmix32(seed) {
		var a = seed >>> 0;
		return function () {
			a = (a + 0x9e3779b9) | 0;
			var t = a ^ (a >>> 16);
			t = Math.imul(t, 0x21f0aaad);
			t = t ^ (t >>> 15);
			t = Math.imul(t, 0x735a2d97);
			return (t ^ (t >>> 15)) >>> 0;
		};
	}

	function rotl(x, k) {
		return (x << k) | (x >>> (32 - k));
	}

	function seedToUint32(seed) {
		if (seed === undefined || seed === null) {
			return (Math.random() * 4294967296) >>> 0;
		}
		if (typeof seed === 'number' && Number.isFinite(seed)) {
			return seed >>> 0;
		}
		// FNV-1a for string (or other) seeds.
		var s = String(seed);
		var h = 0x811c9dc5;
		for (var i = 0; i < s.length; i++) {
			h ^= s.charCodeAt(i);
			h = Math.imul(h, 0x01000193);
		}
		return h >>> 0;
	}

	function checkPositive(name, value) {
		if (typeof value !== 'number' || !(value > 0) || !Number.isFinite(value)) {
			throw new RangeError(name + ' must be a positive finite number');
		}
	}

	/** Seeded generator. `seed`: integer (uses its low 32 bits) or string; omitted → random seed. */
	function rng(seed) {
		var sm = splitmix32(seedToUint32(seed));
		var s0 = sm(), s1 = sm(), s2 = sm(), s3 = sm();
		if ((s0 | s1 | s2 | s3) === 0) {
			s0 = 1;
		}
		var spare = null;

		function nextUint32() {
			var result = Math.imul(rotl(Math.imul(s1, 5), 7), 9) >>> 0;
			var t = s1 << 9;
			s2 ^= s0;
			s3 ^= s1;
			s1 ^= s2;
			s0 ^= s3;
			s2 ^= t;
			s3 = rotl(s3, 11);
			return result;
		}

		function uniform() {
			var hi = nextUint32() >>> 5;
			var lo = nextUint32() >>> 6;
			return (hi * TWO_POW_26 + lo + 0.5) / TWO_POW_53;
		}

		function normal() {
			if (spare !== null) {
				var cached = spare;
				spare = null;
				return cached;
			}
			var radius = Math.sqrt(-2 * Math.log(uniform()));
			var angle = 2 * Math.PI * uniform();
			spare = radius * Math.sin(angle);
			return radius * Math.cos(angle);
		}

		function gamma(shape) {
			checkPositive('gamma shape', shape);
			if (shape < 1) {
				// Gamma(a) = Gamma(a + 1) * U^(1/a)
				return gamma(shape + 1) * Math.pow(uniform(), 1 / shape);
			}
			var d = shape - 1 / 3;
			var c = 1 / Math.sqrt(9 * d);
			for (;;) {
				var x = normal();
				var v = 1 + c * x;
				if (v <= 0) {
					continue;
				}
				v = v * v * v;
				var u = uniform();
				var x2 = x * x;
				if (u < 1 - 0.0331 * x2 * x2) {
					return d * v;
				}
				if (Math.log(u) < 0.5 * x2 + d * (1 - v + Math.log(v))) {
					return d * v;
				}
			}
		}

		function chisq(k) {
			checkPositive('chisq degrees of freedom', k);
			return 2 * gamma(k / 2);
		}

		function studentT(nu) {
			checkPositive('studentT nu', nu);
			return normal() / Math.sqrt(chisq(nu) / nu);
		}

		function unitT(nu) {
			if (typeof nu !== 'number' || !(nu > 2) || !Number.isFinite(nu)) {
				throw new RangeError('unitT needs nu > 2 (finite variance)');
			}
			return studentT(nu) * Math.sqrt((nu - 2) / nu);
		}

		return { uniform: uniform, normal: normal, gamma: gamma, chisq: chisq, studentT: studentT, unitT: unitT, uint32: nextUint32 };
	}

	function finiteValues(arr) {
		var out = [];
		for (var i = 0; i < arr.length; i++) {
			if (Number.isFinite(arr[i])) {
				out.push(arr[i]);
			}
		}
		return out;
	}

	/** Sample quantile with linear interpolation (Hyndman–Fan type 7, numpy's default); non-finite values ignored. */
	function quantile(arr, p) {
		if (!(p >= 0 && p <= 1)) {
			throw new RangeError('p must be in [0, 1]');
		}
		var xs = finiteValues(arr).sort(function (a, b) { return a - b; });
		if (xs.length === 0) {
			return NaN;
		}
		var h = (xs.length - 1) * p;
		var lo = Math.floor(h);
		var hi = Math.min(lo + 1, xs.length - 1);
		return xs[lo] + (h - lo) * (xs[hi] - xs[lo]);
	}

	/** Arithmetic mean of the finite values; NaN when there are none. */
	function mean(arr) {
		var xs = finiteValues(arr);
		if (xs.length === 0) {
			return NaN;
		}
		var sum = 0;
		for (var i = 0; i < xs.length; i++) {
			sum += xs[i];
		}
		return sum / xs.length;
	}

	/** Sample standard deviation (divisor n - 1, two-pass) of the finite values; NaN when fewer than 2. */
	function sd(arr) {
		var xs = finiteValues(arr);
		if (xs.length < 2) {
			return NaN;
		}
		var m = mean(xs);
		var ss = 0;
		for (var i = 0; i < xs.length; i++) {
			ss += (xs[i] - m) * (xs[i] - m);
		}
		return Math.sqrt(ss / (xs.length - 1));
	}

	var LANCZOS = [0.99999999999980993, 676.5203681218851, -1259.1392167224028, 771.32342877765313,
		-176.61502916214059, 12.507343278686905, -0.13857109526572012, 9.9843695780195716e-6, 1.5056327351493116e-7];

	/** log Γ(x) for x > 0 (Lanczos, g = 7, n = 9; relative error about 1e-15). */
	function lgamma(x) {
		if (x < 0.5) {
			return Math.log(Math.PI / Math.abs(Math.sin(Math.PI * x))) - lgamma(1 - x);
		}
		x -= 1;
		var a = LANCZOS[0];
		var t = x + 7.5;
		for (var i = 1; i < 9; i++) {
			a += LANCZOS[i] / (x + i);
		}
		return 0.5 * Math.log(2 * Math.PI) + (x + 0.5) * Math.log(t) - t + Math.log(a);
	}

	/** Standard normal density φ(x). */
	function normPdf(x) {
		return Math.exp(-0.5 * x * x) / Math.sqrt(2 * Math.PI);
	}

	/** Student t density with nu degrees of freedom (scale 1). */
	function tPdf(x, nu) {
		var logc = lgamma((nu + 1) / 2) - lgamma(nu / 2) - 0.5 * Math.log(nu * Math.PI);
		return Math.exp(logc - ((nu + 1) / 2) * Math.log1p(x * x / nu));
	}

	/** Density of the unit-variance t (t_nu scaled by sqrt((nu - 2) / nu)), nu > 2. */
	function unitTPdf(x, nu) {
		var s = Math.sqrt((nu - 2) / nu);
		return tPdf(x / s, nu) / s;
	}

	root.LARand = {
		rng: rng,
		quantile: quantile,
		mean: mean,
		sd: sd,
		lgamma: lgamma,
		normPdf: normPdf,
		tPdf: tPdf,
		unitTPdf: unitTPdf
	};
})(typeof globalThis !== 'undefined' ? globalThis : this);
