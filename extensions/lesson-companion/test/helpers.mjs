import { promises as fsp } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const EXT_DIR = fileURLToPath(new URL('../', import.meta.url));
export const DEMO_FILE = path.join(EXT_DIR, 'demo', 'demo.companion.html');

/** Fresh scratch directory under os.tmpdir() (honours $TMPDIR). */
export function scratchDir() {
	return fsp.mkdtemp(path.join(os.tmpdir(), 'la-companion-test-'));
}
