import assert from 'node:assert/strict';
import { promises as fsp } from 'node:fs';
import { register } from 'node:module';
import path from 'node:path';
import { after, before, test } from 'node:test';
import { DEMO_FILE, EXT_DIR, scratchDir } from './helpers.mjs';

let root;
let config;
let manifest;
before(async () => {
	root = await scratchDir();
	process.env.COPILOT_HOME = path.join(root, 'copilot-home');
	register('./sdk-loader.mjs', import.meta.url);
	manifest = JSON.parse(await fsp.readFile(path.join(EXT_DIR, 'extension.json'), 'utf8'));
	await import('../extension.mjs');
	config = globalThis.__laJoinConfig;
});
after(async () => {
	await fsp.rm(root, { recursive: true, force: true });
});

test('extension.json is valid for request-driven activation', () => {
	assert.deepEqual(Object.keys(manifest).sort(), ['canvases', 'initialization', 'version']);
	assert.equal(manifest.version, 1);
	assert.equal(manifest.initialization, 'module');
	const text = JSON.stringify(manifest);
	assert.ok(!text.includes('null'), 'no null values');
	for (const action of manifest.canvases[0].actions) {
		assert.ok(!action.name.startsWith('canvas.'));
		assert.equal(action.inputSchema.type, 'object');
	}
});

test('registered canvases match extension.json exactly, with a handler per action', () => {
	const canvases = config.canvases.definitions;
	assert.equal(canvases.length, manifest.canvases.length);
	assert.deepEqual(canvases.map(c => c.declaration), manifest.canvases);
	assert.deepEqual(Object.keys(canvases[0].handlers).sort(), ['focus_panel', 'get_state', 'reload']);
	assert.equal(typeof canvases[0].open, 'function');
	assert.equal(typeof canvases[0].onClose, 'function');
});

test('handlers open, act, map errors to CanvasError, store state under COPILOT_HOME, and close', async () => {
	const canvas = config.canvases.definitions[0];
	const session = { log: async () => {} };
	const opened = await canvas.open({ instanceId: 'x1', input: { path: DEMO_FILE }, session });
	assert.match(opened.url, /^http:\/\/127\.0\.0\.1:\d+\/$/);
	const reopened = await canvas.open({ instanceId: 'x1', input: { path: DEMO_FILE }, session });
	assert.equal(reopened.url, opened.url);

	await fetch(new URL('/_la/state', opened.url), { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: '{"panels":{"demo":{"nu":3}}}' });
	const state = await canvas.handlers.get_state({ instanceId: 'x1', input: {}, session });
	assert.deepEqual(state.panels, { demo: { nu: 3 } });
	const files = await fsp.readdir(path.join(root, 'copilot-home', 'extension-data', 'lesson-architect-companion'));
	assert.equal(files.length, 1);

	assert.deepEqual(await canvas.handlers.focus_panel({ instanceId: 'x1', input: { panel: 'demo' }, session }), { ok: true, panel: 'demo', connectedClients: 0 });
	assert.deepEqual(await canvas.handlers.reload({ instanceId: 'x1', input: {}, session }), { ok: true });

	const { CanvasError } = await import('./fake-sdk.mjs');
	await assert.rejects(canvas.open({ instanceId: 'x2', input: { path: '/nowhere/x.companion.html' }, session }),
		err => err instanceof CanvasError && err.code === 'not_found');
	await assert.rejects(canvas.handlers.focus_panel({ instanceId: 'x1', input: { panel: '../x' }, session }),
		err => err instanceof CanvasError && err.code === 'invalid_input');
	await assert.rejects(canvas.handlers.get_state({ instanceId: 'nope', input: {}, session }),
		err => err instanceof CanvasError && err.code === 'not_open');

	await canvas.onClose({ instanceId: 'x1', session });
	await assert.rejects(fetch(opened.url));
});
