import assert from 'node:assert/strict';
import { promises as fsp } from 'node:fs';
import path from 'node:path';
import { after, before, describe, test } from 'node:test';
import { copilotHome, createStore, defaultStateDir, STATE_FORMAT } from '../storage.mjs';
import { CompanionError, panelsError, resolveCompanionInput } from '../validate.mjs';
import { scratchDir } from './helpers.mjs';

let root;
before(async () => {
	root = await scratchDir();
});
after(async () => {
	await fsp.rm(root, { recursive: true, force: true });
});

describe('copilot home', () => {
	test('uses COPILOT_HOME when non-empty, else ~/.copilot', () => {
		assert.equal(copilotHome({ COPILOT_HOME: '/x/home' }), '/x/home');
		assert.match(copilotHome({ COPILOT_HOME: '' }), /\.copilot$/);
		assert.equal(defaultStateDir({ COPILOT_HOME: '/x/home' }), path.join('/x/home', 'extension-data', 'lesson-architect-companion'));
	});
});

describe('store', () => {
	test('missing file reads as empty state; update round-trips and merges by key', async () => {
		const store = createStore({ dir: path.join(root, 'a', 'state') });
		const empty = await store.read('/lessons/x.companion.html');
		assert.deepEqual(empty.panels, {});
		assert.equal(empty.updatedAt, null);
		await store.update('/lessons/x.companion.html', { p1: { nu: 5, on: true } });
		await store.update('/lessons/x.companion.html', { p1: { nu: 7 }, p2: { mode: 'log' } });
		const state = await store.read('/lessons/x.companion.html');
		assert.deepEqual(state.panels, { p1: { nu: 7, on: true }, p2: { mode: 'log' } });
		assert.ok(!Number.isNaN(Date.parse(state.updatedAt)));
		const onDisk = JSON.parse(await fsp.readFile(store.fileFor('/lessons/x.companion.html'), 'utf8'));
		assert.equal(onDisk.format, STATE_FORMAT);
		assert.equal(onDisk.version, 1);
		assert.equal(onDisk.path, '/lessons/x.companion.html');
		assert.match(path.basename(store.fileFor('/lessons/x.companion.html')), /^[0-9a-f]{64}\.json$/);
	});

	test('atomic writes leave no temp files, including under concurrent updates', async () => {
		const dir = path.join(root, 'b');
		const store = createStore({ dir });
		await Promise.all(Array.from({ length: 20 }, (_, i) => store.update('/l/y.companion.html', { p: { [`k${i}`]: i } })));
		const files = await fsp.readdir(dir);
		assert.deepEqual(files, [path.basename(store.fileFor('/l/y.companion.html'))]);
		const state = await store.read('/l/y.companion.html');
		assert.equal(Object.keys(state.panels.p).length, 20);
	});

	test('corrupt or unknown files are reported and never overwritten', async () => {
		const dir = path.join(root, 'c');
		const store = createStore({ dir });
		await fsp.mkdir(dir, { recursive: true });
		const cases = {
			'/l/bad-json.companion.html': '{not json',
			'/l/bad-format.companion.html': JSON.stringify({ format: 'other', version: 1, path: '/l/bad-format.companion.html', updatedAt: null, panels: {} }),
			'/l/bad-version.companion.html': JSON.stringify({ format: STATE_FORMAT, version: 2, path: '/l/bad-version.companion.html', updatedAt: null, panels: {} }),
			'/l/bad-shape.companion.html': JSON.stringify({ format: STATE_FORMAT, version: 1, path: '/l/bad-shape.companion.html', updatedAt: null, panels: { p: { k: [1] } } }),
		};
		for (const [key, text] of Object.entries(cases)) {
			await fsp.writeFile(store.fileFor(key), text);
			await assert.rejects(store.read(key), err => err instanceof CompanionError && err.code === 'state_corrupt');
			await assert.rejects(store.update(key, { p: { k: 1 } }), err => err.code === 'state_corrupt');
			assert.equal(await fsp.readFile(store.fileFor(key), 'utf8'), text);
		}
		assert.equal((await fsp.readdir(dir)).filter(f => f.endsWith('.tmp')).length, 0);
	});

	test('update rejects bad shapes and over-limit merges without writing', async () => {
		const dir = path.join(root, 'd');
		const store = createStore({ dir });
		await assert.rejects(store.update('/l/z.companion.html', { p: { k: Number.NaN } }), err => err.code === 'invalid_state');
		await assert.rejects(fsp.stat(dir), { code: 'ENOENT' });
		const many = Object.fromEntries(Array.from({ length: 64 }, (_, i) => [`k${i}`, i]));
		await store.update('/l/z.companion.html', { p: many });
		await assert.rejects(store.update('/l/z.companion.html', { p: { extra: 1 } }), err => err.code === 'invalid_state');
	});
});

describe('panelsError', () => {
	test('accepts valid shapes', () => {
		assert.equal(panelsError({}), null);
		assert.equal(panelsError({ demo: { nu: 5, label: 'x', on: false, 'a-b_c': -1.5e-3 } }), null);
	});

	test('rejects bad shapes', () => {
		const bad = [
			null, [], 'x', { demo: [] }, { demo: null }, { '1bad': {} }, { 'bad id': {} }, { demo: { '': 1 } },
			{ demo: { k: Infinity } }, { demo: { k: null } }, { demo: { k: { n: 1 } } }, { demo: { k: 'x'.repeat(257) } },
			{ ['a'.repeat(65)]: {} },
			Object.fromEntries(Array.from({ length: 65 }, (_, i) => [`p${i}`, {}])),
			{ demo: Object.fromEntries(Array.from({ length: 65 }, (_, i) => [`k${i}`, 1])) },
		];
		for (const value of bad) {
			assert.notEqual(panelsError(value), null, JSON.stringify(value)?.slice(0, 60));
		}
	});
});

describe('resolveCompanionInput', () => {
	test('validates path input', async () => {
		const dir = path.join(root, 'files');
		await fsp.mkdir(path.join(dir, 'sub.companion.html'), { recursive: true });
		await fsp.writeFile(path.join(dir, 'ok.companion.html'), '<p>hi</p>');
		await fsp.writeFile(path.join(dir, 'big.companion.html'), Buffer.alloc(2 * 1024 * 1024 + 1));
		await fsp.writeFile(path.join(dir, 'plain.html'), 'x');
		await fsp.symlink(path.join(dir, 'plain.html'), path.join(dir, 'link.companion.html'));
		const ok = await resolveCompanionInput({ path: path.join(dir, 'ok.companion.html') });
		assert.equal(ok.realPath, await fsp.realpath(path.join(dir, 'ok.companion.html')));
		const expectCode = async (input, code) => {
			await assert.rejects(resolveCompanionInput(input), err => err instanceof CompanionError && err.code === code);
		};
		await expectCode(null, 'invalid_input');
		await expectCode({ path: 'rel/x.companion.html' }, 'invalid_input');
		await expectCode({ path: path.join(dir, 'plain.html') }, 'invalid_input');
		await expectCode({ path: path.join(dir, 'missing.companion.html') }, 'not_found');
		await expectCode({ path: path.join(dir, 'sub.companion.html') }, 'not_a_file');
		await expectCode({ path: path.join(dir, 'big.companion.html') }, 'too_large');
		await expectCode({ path: path.join(dir, 'link.companion.html') }, 'invalid_input');
	});
});
