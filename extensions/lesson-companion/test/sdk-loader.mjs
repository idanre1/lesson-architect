// Module-resolution hook used by extension.test.mjs: maps the SDK specifier to fake-sdk.mjs.
export async function resolve(specifier, context, nextResolve) {
	if (specifier === '@microsoft/copilot-sdk/extension' || specifier === '@github/copilot-sdk/extension') {
		return { url: new URL('./fake-sdk.mjs', import.meta.url).href, shortCircuit: true };
	}
	return nextResolve(specifier, context);
}
