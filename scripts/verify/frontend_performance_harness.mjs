import crypto from 'node:crypto';
import fs from 'node:fs';

const root = new URL('../../', import.meta.url);
const manifest = new URL('frontend_performance_harness.paths', import.meta.url);

export function performanceHarnessSha256() {
  const files = fs.readFileSync(manifest, 'utf8').trimEnd().split('\n');
  const digest = crypto.createHash('sha256');
  for (const file of files) {
    const contents = fs.readFileSync(new URL(file, root));
    digest.update(file).update('\0').update(String(contents.length)).update('\0').update(contents);
  }
  return digest.digest('hex');
}
