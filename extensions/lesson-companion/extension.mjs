// Lesson Companion canvas: wiring only. Server, storage and validation live in sibling modules.
import { CanvasError, createCanvas, joinSession } from '@microsoft/copilot-sdk/extension';
import manifest from './extension.json' with { type: 'json' };
import { CompanionInstances } from './instances.mjs';
import { createStore } from './storage.mjs';
import { CompanionError } from './validate.mjs';

const instances = new CompanionInstances({ store: createStore() });

function guarded(name, fn) {
	return async ctx => {
		try {
			return await fn(ctx);
		} catch (error) {
			if (error instanceof CanvasError) {
				throw error;
			}
			if (error instanceof CompanionError) {
				throw new CanvasError(error.code, error.message);
			}
			await ctx.session?.log?.(`lesson-companion ${name} failed: ${error?.message ?? error}`, { level: 'error', ephemeral: true });
			throw new CanvasError('internal_error', `${name} failed: ${error?.message ?? error}`);
		}
	};
}

const actionHandlers = {
	focus_panel: ({ instanceId, input }) => instances.focusPanel(instanceId, input?.panel),
	get_state: ({ instanceId }) => instances.getState(instanceId),
	reload: ({ instanceId }) => instances.reload(instanceId),
};

const [declaration] = manifest.canvases;

await joinSession({
	canvases: {
		definitions: [
			createCanvas({
				...declaration,
				actions: declaration.actions.map(action => {
					if (!Object.hasOwn(actionHandlers, action.name)) {
						throw new Error(`No handler for action "${action.name}" declared in extension.json`);
					}
					return { ...action, handler: guarded(action.name, actionHandlers[action.name]) };
				}),
				open: guarded('open', ({ instanceId, input }) => instances.open(instanceId, input)),
				onClose: guarded('close', ({ instanceId }) => instances.close(instanceId)),
			}),
		],
	},
});
