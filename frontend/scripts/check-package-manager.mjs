import { readFileSync } from 'node:fs';

const manifest = JSON.parse(readFileSync(new URL('../package.json', import.meta.url), 'utf8'));
const expected = manifest.packageManager.replace('@', '/');
const actual = (process.env.npm_config_user_agent || '').split(' ')[0];
if (actual !== expected) {
  console.error('Utiliser exclusivement ' + manifest.packageManager + ' (Corepack ou installation autonome).');
  process.exitCode = 1;
}
