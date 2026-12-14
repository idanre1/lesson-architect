// Private learner-state storage: one JSON file per companion file, keyed by the sha256 of its realpath.
// Importable without the Copilot SDK so it can be unit-tested with `node --test`.

import { createHash, randomBytes } from 'node:crypto';
import { promises as fsp } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { CompanionError, panelsError } from './validate.mjs';

export const CANVAS_ID = 'lesson-architect-companion';
export const STATE_FORMAT = 'lesson-architect-companion-state';
export const STATE_VERSION = 1;

/** Copilot home shared by every host: $COPILOT_HOME when non-empty, else ~/.copilot. */
export function copilotHome(env = process.env) {
	return env.COPILOT_HOME ? env.COPILOT_HOME : path.join(os.homedir(), '.copilot');
}

export function defaultStateDir(env = process.env) {
	return path.join(copilotHome(env), 'extension-data', CANVAS_ID);
}

function emptyState(realPath) {
	return { format: STATE_FORMAT, version: STATE_VERSION, path: realPath, updatedAt: null, panels: {} };
}

function corrupt(file, why) {
	return new CompanionError('state_corrupt', `learner state file ${file} is unreadable (${why}); it was left untouched`);
}

/**
 * Creates a store rooted at `dir` (created on first write).
 * State record: {format, version: 1, path: realpath, updatedAt: ISO-8601 string | null, panels: {panel: {key: value}}}.
 */
export function createStore({ dir = defaultStateDir() } = {}) {
	// Serializes read-modify-write per state file within this process.
	const queues = new Map();

	function fileFor(realPath) {
		const hash = createHash('sha256').update(realPath, 'utf8').digest('hex');
		return path.join(dir, `${hash}.json`);
	}

	async function read(realPath) {
		const file = fileFor(realPath);
		let text;
		try {
			text = await fsp.readFile(file, 'utf8');
		} catch (error) {
			if (error?.code === 'ENOENT') {
				return emptyState(realPath);
			}
			throw new CompanionError('storage_error', `cannot read learner state ${file}: ${error?.message ?? error}`);
		}
		let data;
		try {
			data = JSON.parse(text);
		} catch {
			throw corrupt(file, 'invalid JSON');
		}
		if (data === null || typeof data !== 'object' || Array.isArray(data)) {
			throw corrupt(file, 'not an object');
		}
		if (data.format !== STATE_FORMAT) {
			throw corrupt(file, 'unknown format marker');
		}
		if (data.version !== STATE_VERSION) {
			throw corrupt(file, `unsupported version ${JSON.stringify(data.version)}`);
		}
		if (data.path !== realPath) {
			throw corrupt(file, 'path does not match the companion file');
		}
		if (data.updatedAt !== null && (typeof data.updatedAt !== 'string' || Number.isNaN(Date.parse(data.updatedAt)))) {
			throw corrupt(file, 'invalid updatedAt');
		}
		const why = panelsError(data.panels);
		if (why) {
			throw corrupt(file, why);
		}
		return { format: STATE_FORMAT, version: STATE_VERSION, path: realPath, updatedAt: data.updatedAt, panels: data.panels };
	}

	async function writeAtomic(file, record) {
		await fsp.mkdir(dir, { recursive: true });
		const tmp = path.join(dir, `.${path.basename(file)}.${process.pid}.${randomBytes(6).toString('hex')}.tmp`);
		try {
			await fsp.writeFile(tmp, `${JSON.stringify(record, null, '\t')}\n`, { flag: 'wx', mode: 0o600 });
			await fsp.rename(tmp, file);
		} catch (error) {
			await fsp.rm(tmp, { force: true }).catch(() => {});
			throw new CompanionError('storage_error', `cannot write learner state ${file}: ${error?.message ?? error}`);
		}
	}

	/**
	 * Merges `patch` ({panel: {key: value}}) into the stored state at key level and writes it atomically.
	 * Refuses to touch a corrupt or unknown-format file.
	 */
	function update(realPath, patch) {
		const why = panelsError(patch);
		if (why) {
			return Promise.reject(new CompanionError('invalid_state', why));
		}
		const previous = queues.get(realPath) ?? Promise.resolve();
		const run = previous.catch(() => {}).then(async () => {
			const current = await read(realPath);
			const panels = { ...current.panels };
			for (const [panelId, values] of Object.entries(patch)) {
				panels[panelId] = { ...(panels[panelId] ?? {}), ...values };
			}
			const mergedWhy = panelsError(panels);
			if (mergedWhy) {
				throw new CompanionError('invalid_state', `merged state exceeds limits: ${mergedWhy}`);
			}
			const record = { format: STATE_FORMAT, version: STATE_VERSION, path: realPath, updatedAt: new Date().toISOString(), panels };
			await writeAtomic(fileFor(realPath), record);
			return record;
		});
		queues.set(realPath, run);
		run.finally(() => {
			if (queues.get(realPath) === run) {
				queues.delete(realPath);
			}
		}).catch(() => {});
		return run;
	}

	return { dir, fileFor, read, update };
}

/** Public view of a state record (what routes and the get_state action return). */
export function publicState(record) {
	return { path: record.path, updatedAt: record.updatedAt, panels: record.panels };
}
