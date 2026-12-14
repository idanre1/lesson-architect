// Input validation shared by the canvas handlers, the HTTP server and storage.
// Importable without the Copilot SDK so it can be unit-tested with `node --test`.

import { promises as fsp } from 'node:fs';
import path from 'node:path';

export const ID_RE = /^[A-Za-z][\w-]{0,63}$/;
export const COMPANION_SUFFIX = '.companion.html';
export const MAX_COMPANION_BYTES = 2 * 1024 * 1024;
export const MAX_PANELS = 64;
export const MAX_KEYS_PER_PANEL = 64;
export const MAX_STRING_LENGTH = 256;

/** Expected failure carrying a stable machine-readable code (mapped to CanvasError by extension.mjs). */
export class CompanionError extends Error {
	constructor(code, message) {
		super(message);
		this.name = 'CompanionError';
		this.code = code;
	}
}

function isPlainObject(value) {
	if (value === null || typeof value !== 'object' || Array.isArray(value)) {
		return false;
	}
	const proto = Object.getPrototypeOf(value);
	return proto === Object.prototype || proto === null;
}

/**
 * Checks a learner-state `panels` object: {<panelId>: {<key>: number|string|boolean}}.
 * Returns an error message, or null when the shape is valid.
 */
export function panelsError(panels) {
	if (!isPlainObject(panels)) {
		return 'panels must be an object';
	}
	const panelIds = Object.keys(panels);
	if (panelIds.length > MAX_PANELS) {
		return `at most ${MAX_PANELS} panels are allowed`;
	}
	for (const panelId of panelIds) {
		if (!ID_RE.test(panelId)) {
			return `invalid panel id ${JSON.stringify(panelId.slice(0, 80))}`;
		}
		const values = panels[panelId];
		if (!isPlainObject(values)) {
			return `panel ${panelId} must be an object`;
		}
		const keys = Object.keys(values);
		if (keys.length > MAX_KEYS_PER_PANEL) {
			return `panel ${panelId} has more than ${MAX_KEYS_PER_PANEL} keys`;
		}
		for (const key of keys) {
			if (!ID_RE.test(key)) {
				return `invalid key ${JSON.stringify(key.slice(0, 80))} in panel ${panelId}`;
			}
			const value = values[key];
			if (typeof value === 'number') {
				if (!Number.isFinite(value)) {
					return `${panelId}.${key} must be a finite number`;
				}
			} else if (typeof value === 'string') {
				if (value.length > MAX_STRING_LENGTH) {
					return `${panelId}.${key} is longer than ${MAX_STRING_LENGTH} characters`;
				}
			} else if (typeof value !== 'boolean') {
				return `${panelId}.${key} must be a number, string or boolean`;
			}
		}
	}
	return null;
}

export function validatePanelId(panel) {
	if (typeof panel !== 'string' || !ID_RE.test(panel)) {
		throw new CompanionError('invalid_input', 'panel must match ^[A-Za-z][\\w-]{0,63}$');
	}
	return panel;
}

/**
 * Validates the canvas open input and resolves the companion file.
 * @param {unknown} input Canvas open input; must be {path: absolute path to a *.companion.html file ≤ 2 MiB}.
 * @returns {Promise<{path: string, realPath: string}>} Normalized input path and its realpath (the state key).
 */
export async function resolveCompanionInput(input) {
	if (!isPlainObject(input) || typeof input.path !== 'string' || input.path.length === 0) {
		throw new CompanionError('invalid_input', 'input must be an object with a string "path"');
	}
	const raw = input.path;
	if (raw.includes('\0') || !path.isAbsolute(raw)) {
		throw new CompanionError('invalid_input', 'path must be an absolute file path');
	}
	const normalized = path.normalize(raw);
	if (!normalized.endsWith(COMPANION_SUFFIX)) {
		throw new CompanionError('invalid_input', `path must end with ${COMPANION_SUFFIX}`);
	}
	let realPath;
	try {
		realPath = await fsp.realpath(normalized);
	} catch (error) {
		if (error?.code === 'ENOENT' || error?.code === 'ENOTDIR') {
			throw new CompanionError('not_found', `companion file not found: ${normalized}`);
		}
		throw new CompanionError('io_error', `cannot resolve ${normalized}: ${error?.message ?? error}`);
	}
	// A symlink must not smuggle an arbitrary file into the served page.
	if (!realPath.endsWith(COMPANION_SUFFIX)) {
		throw new CompanionError('invalid_input', `path resolves to a file not ending with ${COMPANION_SUFFIX}`);
	}
	await checkCompanionFile(realPath);
	return { path: normalized, realPath };
}

/** Re-checks that a resolved companion file is still a regular file within the size limit; returns its size. */
export async function checkCompanionFile(realPath) {
	let stat;
	try {
		stat = await fsp.stat(realPath);
	} catch (error) {
		if (error?.code === 'ENOENT') {
			throw new CompanionError('not_found', `companion file not found: ${realPath}`);
		}
		throw new CompanionError('io_error', `cannot read ${realPath}: ${error?.message ?? error}`);
	}
	if (!stat.isFile()) {
		throw new CompanionError('not_a_file', `not a regular file: ${realPath}`);
	}
	if (stat.size > MAX_COMPANION_BYTES) {
		throw new CompanionError('too_large', `companion file is ${stat.size} bytes; the limit is ${MAX_COMPANION_BYTES}`);
	}
	return stat.size;
}
