// Canvas-instance bookkeeping: one live companion server per instanceId.
// Importable without the Copilot SDK so it can be unit-tested with `node --test`.

import path from 'node:path';
import { startCompanionServer } from './server.mjs';
import { publicState } from './storage.mjs';
import { COMPANION_SUFFIX, CompanionError, resolveCompanionInput, validatePanelId } from './validate.mjs';

export class CompanionInstances {
	/**
	 * @param {object} options
	 * @param {{read: Function, update: Function}} options.store Learner-state store from storage.mjs.
	 * @param {string} [options.assetsDir] Override for the client assets directory.
	 */
	constructor({ store, assetsDir }) {
		this.store = store;
		this.assetsDir = assetsDir;
		this.entries = new Map();
		this.pending = new Map();
	}

	/** Runs `task` after any in-flight open/close for the same instance. */
	serialize(instanceId, task) {
		const previous = this.pending.get(instanceId) ?? Promise.resolve();
		const run = previous.catch(() => {}).then(task);
		this.pending.set(instanceId, run);
		run.finally(() => {
			if (this.pending.get(instanceId) === run) {
				this.pending.delete(instanceId);
			}
		}).catch(() => {});
		return run;
	}

	/**
	 * Opens (or reuses) the server for `instanceId`. Same file → same live server; another file → replace it.
	 * @returns {Promise<{url: string, title: string}>}
	 */
	open(instanceId, input) {
		return this.serialize(instanceId, async () => {
			const { realPath } = await resolveCompanionInput(input);
			// Surface unreadable or corrupt learner state at open time instead of in the page.
			await this.store.read(realPath);
			let entry = this.entries.get(instanceId);
			if (entry && (entry.realPath !== realPath || !entry.server.isLive())) {
				this.entries.delete(instanceId);
				await entry.server.close();
				entry = undefined;
			}
			if (!entry) {
				const server = await startCompanionServer({ realPath, store: this.store, ...(this.assetsDir ? { assetsDir: this.assetsDir } : {}) });
				entry = { realPath, server };
				this.entries.set(instanceId, entry);
			}
			return { url: entry.server.url, title: `Lesson Companion: ${path.basename(realPath, COMPANION_SUFFIX)}` };
		});
	}

	get(instanceId) {
		const entry = this.entries.get(instanceId);
		if (!entry || !entry.server.isLive()) {
			throw new CompanionError('not_open', `canvas instance ${instanceId} is not open; open it with {path} first`);
		}
		return entry;
	}

	focusPanel(instanceId, panel) {
		validatePanelId(panel);
		const entry = this.get(instanceId);
		const connectedClients = entry.server.broadcast('focus', { panel });
		return { ok: true, panel, connectedClients };
	}

	async getState(instanceId) {
		const entry = this.get(instanceId);
		return publicState(await this.store.read(entry.realPath));
	}

	reload(instanceId) {
		this.get(instanceId).server.broadcast('reload');
		return { ok: true };
	}

	close(instanceId) {
		return this.serialize(instanceId, async () => {
			const entry = this.entries.get(instanceId);
			this.entries.delete(instanceId);
			await entry?.server.close();
		});
	}

	async closeAll() {
		await Promise.all([...this.entries.keys()].map(id => this.close(id)));
	}
}
