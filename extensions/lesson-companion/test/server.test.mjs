import assert from 'node:assert/strict';
import { promises as fsp } from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { after, before, describe, test } from 'node:test';
import { CompanionInstances } from '../instances.mjs';
import { startCompanionServer } from '../server.mjs';
import { createStore } from '../storage.mjs';
import { DEMO_FILE, scratchDir } from './helpers.mjs';

let root;
let store;
let server;
let realDemo;

before(async () => {
	root = await scratchDir();
	store = createStore({ dir: path.join(root, 'state') });
	realDemo = await fsp.realpath(DEMO_FILE);
	server = await startCompanionServer({ realPath: realDemo, store });
});
after(async () => {
	await server?.close();
	await fsp.rm(root, { recursive: true, force: true });
});

function url(p) {
	return new URL(p, server.url).href;
}

/** Opens the SSE stream and resolves with a reader that waits for a named event. */
function openEvents(base) {
	return new Promise((resolve, reject) => {
		const req = http.get(new URL('/_la/events', base), res => {
			res.setEncoding('utf8');
			let buffer = '';
			const waiters = [];
			res.on('data', chunk => {
				buffer += chunk;
				for (const w of [...waiters]) {
					const m = buffer.match(new RegExp(`event: ${w.name}\\ndata: (.*)\\n\\n`));
					if (m) {
						waiters.splice(waiters.indexOf(w), 1);
						w.resolve(JSON.parse(m[1]));
					}
				}
			});
			resolve({
				res,
				headers: res.headers,
				next: name => new Promise(r => waiters.push({ name, resolve: r })),
				get buffer() { return buffer; },
				close: () => req.destroy(),
			});
		});
		req.on('error', reject);
	});
}

describe('companion server routes', () => {
	test('binds to 127.0.0.1 on an ephemeral port', () => {
		assert.match(server.url, /^http:\/\/127\.0\.0\.1:\d+\/$/);
	});

	test('GET / serves the companion file fresh, uncached, with a CSP', async () => {
		const res = await fetch(url('/'));
		assert.equal(res.status, 200);
		assert.match(res.headers.get('content-type'), /^text\/html/);
		assert.equal(res.headers.get('cache-control'), 'no-store');
		const csp = res.headers.get('content-security-policy');
		assert.match(csp, /default-src 'self'/);
		assert.match(csp, /script-src 'self' 'unsafe-inline'/);
		assert.equal(await res.text(), await fsp.readFile(realDemo, 'utf8'));
	});

	test('serves the four client assets', async () => {
		for (const [name, type] of [['companion.js', /javascript/], ['plot.js', /javascript/], ['rand.js', /javascript/], ['base.css', /text\/css/]]) {
			const res = await fetch(url(`/_la/${name}`));
			assert.equal(res.status, 200, name);
			assert.match(res.headers.get('content-type'), type);
			assert.ok((await res.text()).length > 100);
		}
	});

	test('PUT then GET state round-trips; invalid bodies are rejected', async () => {
		let res = await fetch(url('/_la/state'));
		assert.deepEqual(await res.json(), { path: realDemo, updatedAt: null, panels: {} });
		res = await fetch(url('/_la/state'), { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ panels: { demo: { nu: 4.5, logy: true } } }) });
		assert.equal(res.status, 200);
		res = await fetch(url('/_la/state'));
		const state = await res.json();
		assert.deepEqual(state.panels, { demo: { nu: 4.5, logy: true } });
		assert.equal(state.path, realDemo);

		const put = (body, type = 'application/json') => fetch(url('/_la/state'), { method: 'PUT', headers: { 'Content-Type': type }, body });
		assert.equal((await put('{"panels":{"demo":{"nu":"x"}}}', 'text/plain')).status, 415);
		assert.equal((await put('not json')).status, 400);
		assert.equal((await put('{"panels":{"demo":{"nu":[1]}}}')).status, 400);
		assert.equal((await put('{"panels":{},"extra":1}')).status, 400);
		assert.equal((await put('{"panels":{"9bad":{}}}')).status, 400);
		assert.equal((await put(JSON.stringify({ panels: { demo: { s: 'x'.repeat(70 * 1024) } } }))).status, 413);
		res = await fetch(url('/_la/state'));
		assert.deepEqual((await res.json()).panels, { demo: { nu: 4.5, logy: true } });
	});

	test('unknown paths are 404 and wrong methods 405', async () => {
		assert.equal((await fetch(url('/nope'))).status, 404);
		assert.equal((await fetch(url('/_la/other.js'))).status, 404);
		assert.equal((await fetch(url('/_la/../etc/passwd'))).status, 404);
		const res = await fetch(url('/'), { method: 'POST', body: 'x' });
		assert.equal(res.status, 405);
		assert.equal(res.headers.get('allow'), 'GET');
		assert.equal((await fetch(url('/_la/state'), { method: 'DELETE' })).status, 405);
		assert.equal((await fetch(url('/_la/plot.js'), { method: 'PUT', body: 'x' })).status, 405);
	});

	test('SSE delivers focus and reload events', async () => {
		const sse = await openEvents(server.url);
		try {
			assert.match(sse.headers['content-type'], /^text\/event-stream/);
			while (server.clientCount() === 0) {
				await new Promise(r => setTimeout(r, 10));
			}
			const focus = sse.next('focus');
			assert.equal(server.broadcast('focus', { panel: 'demo' }), 1);
			assert.deepEqual(await focus, { panel: 'demo' });
			const reload = sse.next('reload');
			server.broadcast('reload');
			assert.deepEqual(await reload, {});
		} finally {
			sse.close();
		}
	});

	test('corrupt state gives HTTP 500 JSON and stays untouched', async () => {
		const dir = path.join(root, 'corrupt');
		const corruptStore = createStore({ dir });
		await fsp.mkdir(dir, { recursive: true });
		await fsp.writeFile(corruptStore.fileFor(realDemo), '{"format":"nope"}');
		const s = await startCompanionServer({ realPath: realDemo, store: corruptStore });
		try {
			const get = await fetch(new URL('/_la/state', s.url));
			assert.equal(get.status, 500);
			assert.equal((await get.json()).error.code, 'state_corrupt');
			const put = await fetch(new URL('/_la/state', s.url), { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: '{"panels":{"a":{"b":1}}}' });
			assert.equal(put.status, 500);
			assert.equal(await fsp.readFile(corruptStore.fileFor(realDemo), 'utf8'), '{"format":"nope"}');
		} finally {
			await s.close();
		}
	});
});

describe('canvas instances', () => {
	test('open is idempotent per path, replaces the server for a new path, and close stops it', async () => {
		const dir = path.join(root, 'inst');
		await fsp.mkdir(dir, { recursive: true });
		const other = path.join(dir, 'other.companion.html');
		await fsp.writeFile(other, '<section class="la-panel" id="p1"></section>');
		const instances = new CompanionInstances({ store: createStore({ dir: path.join(dir, 'state') }) });
		try {
			const first = await instances.open('i1', { path: DEMO_FILE });
			const again = await instances.open('i1', { path: DEMO_FILE });
			assert.equal(again.url, first.url);
			assert.equal(first.title, 'Lesson Companion: demo');
			const replaced = await instances.open('i1', { path: other });
			assert.notEqual(replaced.url, first.url);
			await assert.rejects(fetch(first.url));
			assert.equal((await fetch(replaced.url)).status, 200);

			const sse = await openEvents(replaced.url);
			while (instances.get('i1').server.clientCount() === 0) {
				await new Promise(r => setTimeout(r, 10));
			}
			const focus = sse.next('focus');
			assert.deepEqual(instances.focusPanel('i1', 'p1'), { ok: true, panel: 'p1', connectedClients: 1 });
			assert.deepEqual(await focus, { panel: 'p1' });
			assert.deepEqual(instances.reload('i1'), { ok: true });
			sse.close();
			assert.throws(() => instances.focusPanel('i1', 'bad id'), { code: 'invalid_input' });

			await fetch(new URL('/_la/state', replaced.url), { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: '{"panels":{"p1":{"k":2}}}' });
			const state = await instances.getState('i1');
			assert.deepEqual(state.panels, { p1: { k: 2 } });
			assert.equal(state.path, await fsp.realpath(other));
			assert.ok(state.updatedAt);

			await instances.close('i1');
			await assert.rejects(fetch(replaced.url));
			assert.throws(() => instances.reload('i1'), { code: 'not_open' });
			await assert.rejects(instances.open('i2', { path: path.join(dir, 'missing.companion.html') }), { code: 'not_found' });
		} finally {
			await instances.closeAll();
		}
	});
});
