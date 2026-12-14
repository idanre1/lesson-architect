// Per-instance HTTP server for a lesson companion page. Bound to 127.0.0.1 on an ephemeral port.
// Importable without the Copilot SDK so it can be unit-tested with `node --test`.

import { promises as fsp } from 'node:fs';
import { createServer } from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { publicState } from './storage.mjs';
import { CompanionError, checkCompanionFile } from './validate.mjs';

export const DEFAULT_ASSETS_DIR = fileURLToPath(new URL('./assets/', import.meta.url));
export const MAX_STATE_BODY_BYTES = 64 * 1024;
export const KEEPALIVE_MS = 25_000;

const ASSETS = {
	'/_la/companion.js': ['companion.js', 'text/javascript; charset=utf-8'],
	'/_la/plot.js': ['plot.js', 'text/javascript; charset=utf-8'],
	'/_la/rand.js': ['rand.js', 'text/javascript; charset=utf-8'],
	'/_la/base.css': ['base.css', 'text/css; charset=utf-8'],
};

const PAGE_CSP = [
	"default-src 'self'",
	"script-src 'self' 'unsafe-inline'",
	"style-src 'self' 'unsafe-inline'",
	"img-src 'self' data:",
	"font-src 'self'",
	"connect-src 'self'",
	"object-src 'none'",
	"base-uri 'none'",
	"form-action 'none'",
].join('; ');

export function escapeHtml(value) {
	return String(value).replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch]);
}

function send(res, status, body, contentType, extraHeaders = {}) {
	const buffer = Buffer.isBuffer(body) ? body : Buffer.from(body, 'utf8');
	res.writeHead(status, {
		'Content-Type': contentType,
		'Content-Length': buffer.length,
		'Cache-Control': 'no-store',
		'X-Content-Type-Options': 'nosniff',
		'Referrer-Policy': 'no-referrer',
		...extraHeaders,
	});
	res.end(buffer);
}

function sendJson(res, status, value, extraHeaders) {
	send(res, status, JSON.stringify(value), 'application/json; charset=utf-8', extraHeaders);
}

function sendError(res, status, code, message, extraHeaders) {
	sendJson(res, status, { error: { code, message } }, extraHeaders);
}

function errorStatus(error) {
	switch (error?.code) {
		case 'invalid_state':
		case 'invalid_input':
			return 400;
		case 'not_found':
			return 404;
		case 'too_large':
			return 413;
		default:
			return 500;
	}
}

function readBody(req, limit) {
	return new Promise((resolve, reject) => {
		const declared = Number(req.headers['content-length']);
		if (Number.isFinite(declared) && declared > limit) {
			reject(new CompanionError('too_large', `request body exceeds ${limit} bytes`));
			req.resume();
			return;
		}
		const chunks = [];
		let size = 0;
		let failed = false;
		req.on('data', chunk => {
			if (failed) {
				return;
			}
			size += chunk.length;
			if (size > limit) {
				failed = true;
				reject(new CompanionError('too_large', `request body exceeds ${limit} bytes`));
				return;
			}
			chunks.push(chunk);
		});
		req.on('end', () => {
			if (!failed) {
				resolve(Buffer.concat(chunks).toString('utf8'));
			}
		});
		req.on('error', error => {
			if (!failed) {
				failed = true;
				reject(error);
			}
		});
	});
}

/**
 * Starts the companion server for one canvas instance.
 * @param {object} options
 * @param {string} options.realPath Realpath of the validated *.companion.html file (re-read on every GET /).
 * @param {{read: Function, update: Function}} options.store Learner-state store from storage.mjs.
 * @param {string} [options.assetsDir] Directory holding companion.js, plot.js, rand.js and base.css.
 * @param {number} [options.keepaliveMs] Interval between SSE keepalive comments, in milliseconds.
 * @returns {Promise<{url: string, port: number, realPath: string, broadcast: Function, clientCount: Function, close: Function, isLive: Function}>}
 */
export async function startCompanionServer({ realPath, store, assetsDir = DEFAULT_ASSETS_DIR, keepaliveMs = KEEPALIVE_MS }) {
	const clients = new Set();
	let live = true;

	async function servePage(res) {
		try {
			await checkCompanionFile(realPath);
			const html = await fsp.readFile(realPath);
			send(res, 200, html, 'text/html; charset=utf-8', { 'Content-Security-Policy': PAGE_CSP });
		} catch (error) {
			const status = error?.code === 'not_found' ? 404 : 500;
			const page = `<!doctype html><meta charset="utf-8"><title>Lesson Companion</title>`
				+ `<p role="alert">Cannot show ${escapeHtml(path.basename(realPath))}: ${escapeHtml(error?.message ?? error)}</p>`;
			send(res, status, page, 'text/html; charset=utf-8', { 'Content-Security-Policy': PAGE_CSP });
		}
	}

	async function serveAsset(res, [file, contentType]) {
		try {
			send(res, 200, await fsp.readFile(path.join(assetsDir, file)), contentType);
		} catch (error) {
			sendError(res, 500, 'asset_error', `cannot read asset ${file}: ${error?.message ?? error}`);
		}
	}

	async function getState(res) {
		try {
			sendJson(res, 200, publicState(await store.read(realPath)));
		} catch (error) {
			sendError(res, errorStatus(error), error?.code ?? 'internal_error', error?.message ?? String(error));
		}
	}

	async function putState(req, res) {
		try {
			const contentType = String(req.headers['content-type'] ?? '').split(';')[0].trim().toLowerCase();
			if (contentType !== 'application/json') {
				// Also forces a CORS preflight (which is refused) for cross-origin callers.
				sendError(res, 415, 'unsupported_media_type', 'Content-Type must be application/json');
				req.resume();
				return;
			}
			const text = await readBody(req, MAX_STATE_BODY_BYTES);
			let body;
			try {
				body = JSON.parse(text);
			} catch {
				throw new CompanionError('invalid_state', 'body is not valid JSON');
			}
			if (body === null || typeof body !== 'object' || Array.isArray(body) || Object.keys(body).some(k => k !== 'panels')) {
				throw new CompanionError('invalid_state', 'body must be {"panels": {...}}');
			}
			sendJson(res, 200, publicState(await store.update(realPath, body.panels)));
		} catch (error) {
			sendError(res, errorStatus(error), error?.code ?? 'internal_error', error?.message ?? String(error), { Connection: 'close' });
		}
	}

	function openEvents(req, res) {
		res.writeHead(200, {
			'Content-Type': 'text/event-stream; charset=utf-8',
			'Cache-Control': 'no-store',
			'X-Content-Type-Options': 'nosniff',
			'X-Accel-Buffering': 'no',
			Connection: 'keep-alive',
		});
		res.write('retry: 2000\n: connected\n\n');
		const timer = setInterval(() => res.write(': keepalive\n\n'), keepaliveMs);
		timer.unref?.();
		const client = { res, timer };
		clients.add(client);
		const drop = () => {
			clearInterval(timer);
			clients.delete(client);
		};
		req.on('close', drop);
		res.on('error', drop);
	}

	const routes = {
		'/': { GET: (req, res) => servePage(res) },
		'/_la/state': { GET: (req, res) => getState(res), PUT: putState },
		'/_la/events': { GET: openEvents },
	};
	for (const [route, asset] of Object.entries(ASSETS)) {
		routes[route] = { GET: (req, res) => serveAsset(res, asset) };
	}

	const server = createServer((req, res) => {
		let pathname;
		try {
			pathname = new URL(req.url ?? '/', 'http://127.0.0.1').pathname;
		} catch {
			sendError(res, 400, 'bad_request', 'invalid request URL');
			return;
		}
		const route = Object.hasOwn(routes, pathname) ? routes[pathname] : undefined;
		if (!route) {
			sendError(res, 404, 'not_found', 'not found');
			req.resume();
			return;
		}
		const handler = Object.hasOwn(route, req.method ?? '') ? route[req.method] : undefined;
		if (!handler) {
			sendError(res, 405, 'method_not_allowed', 'method not allowed', { Allow: Object.keys(route).join(', ') });
			req.resume();
			return;
		}
		Promise.resolve(handler(req, res)).catch(error => {
			if (!res.headersSent) {
				sendError(res, 500, 'internal_error', error?.message ?? String(error));
			} else {
				res.destroy();
			}
		});
	});

	await new Promise((resolve, reject) => {
		server.once('error', reject);
		server.listen(0, '127.0.0.1', () => {
			server.off('error', reject);
			resolve();
		});
	});
	server.on('close', () => {
		live = false;
	});
	const { port } = server.address();

	function broadcast(event, data = {}) {
		const frame = `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;
		for (const client of clients) {
			client.res.write(frame);
		}
		return clients.size;
	}

	function close() {
		live = false;
		for (const client of clients) {
			clearInterval(client.timer);
			client.res.end();
		}
		clients.clear();
		return new Promise(resolve => {
			server.close(() => resolve());
			server.closeAllConnections?.();
		});
	}

	return {
		url: `http://127.0.0.1:${port}/`,
		port,
		realPath,
		broadcast,
		clientCount: () => clients.size,
		close,
		isLive: () => live && server.listening,
	};
}
