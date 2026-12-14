// Stand-in for @microsoft/copilot-sdk/extension so extension.mjs can be loaded under `node --test`.
export class CanvasError extends Error {
	constructor(code, message) {
		super(message);
		this.code = code;
	}
}

export function createCanvas(options) {
	const { open, onClose, ...declaration } = options;
	return {
		declaration: { ...declaration, actions: declaration.actions?.map(({ handler, ...rest }) => rest) },
		handlers: Object.fromEntries((declaration.actions ?? []).map(a => [a.name, a.handler])),
		open,
		onClose,
	};
}

export async function joinSession(config) {
	globalThis.__laJoinConfig = config;
	return { log: async () => {} };
}
