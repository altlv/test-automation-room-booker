// Negative controls: plant one defect at a time in the app, run the whole e2e suite, and record which tests fail.
// A defect that no test catches is a gap. Every file is restored afterwards, also when the run is interrupted.
// Usage: node scripts/negative-controls.mjs [--shard=i/n] [defect-id ...]
// Runs the Chromium browser tests and BDD scenarios (projects e2e and bdd); --shard splits the defects over parallel
// CI jobs. First it runs the suite on the unchanged code (skip with --no-baseline) and stops with exit 2 if anything
// fails there. Exits 1 when any defect is not caught.
import { spawnSync } from 'node:child_process';
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import path from 'node:path';
import { APP, DEFECTS, withDefect } from './defects.mjs';

const E2E = path.resolve(import.meta.dirname, '..');
const args = process.argv.slice(2);
const shardArg = args.find((a) => a.startsWith('--shard='));
const [shard, shards] = shardArg ? shardArg.slice(8).split('/').map(Number) : [1, 1];
if (!(shard >= 1 && shard <= shards)) throw new Error(`--shard must be i/n with 1 <= i <= n, got ${shardArg}`);
const wanted = args.filter((a) => !a.startsWith('--'));
const unknown = wanted.filter((id) => !DEFECTS.some((d) => d.id === id));
if (unknown.length) throw new Error(`Unknown defect id(s): ${unknown.join(', ')}`);
const chosen = DEFECTS.filter((d) => !wanted.length || wanted.includes(d.id)).filter((_, i) => i % shards === shard - 1);
console.log(`Shard ${shard}/${shards}: ${chosen.length} defect(s)`);

/** Runs the Chromium browser tests and BDD scenarios; returns the titles of the tests that did not pass. */
function runSuite() {
  spawnSync('npx', ['bddgen'], { cwd: E2E, shell: true });
  const run = spawnSync('npx', ['playwright', 'test', '--project', 'e2e', '--project', 'bdd', '--reporter=json'], { cwd: E2E, encoding: 'utf-8', shell: true, maxBuffer: 64 * 1024 * 1024,
    env: { ...process.env, PLAYWRIGHT_JSON_OUTPUT_NAME: '' } });
  const start = run.stdout.indexOf('{');
  if (start < 0) throw new Error(`Playwright produced no JSON report:\n${run.stdout}\n${run.stderr}`);
  const report = JSON.parse(run.stdout.slice(start));
  const failed = [];
  const walk = (suite, trail) => {
    for (const spec of suite.specs ?? []) for (const t of spec.tests) if (t.results.some((r) => r.status !== 'passed' && r.status !== 'skipped'))
      failed.push(`${spec.file} › ${[...trail, spec.title].join(' › ')}`);
    for (const child of suite.suites ?? []) walk(child, suite.title && !suite.title.endsWith('.ts') ? [...trail, suite.title] : trail);
  };
  for (const suite of report.suites) walk(suite, []);
  return failed;
}

// The control for the controls: on the unchanged code every test must pass, or a "caught" below could be a flake.
if (!args.includes('--no-baseline')) {
  const failing = runSuite();
  if (failing.length) {
    console.log(`BASELINE FAILED: ${failing.length} test(s) fail on the unchanged code, so no defect result would mean anything:\n${failing.join('\n')}`);
    process.exit(2);
  }
  console.log('Baseline: every test passes on the unchanged code.');
}
const results = [];
for (const defect of chosen) {
  const file = path.join(APP, defect.file);
  const original = readFileSync(file, 'utf-8');
  const planted = withDefect(defect, original);
  const restore = () => writeFileSync(file, original);
  process.once('SIGINT', () => { restore(); process.exit(130); });
  writeFileSync(file, planted);
  const started = Date.now();
  let failed;
  try { failed = runSuite(); } finally { restore(); }
  results.push({ id: defect.id, file: defect.file, what: defect.what, caughtBy: failed.length, failedTests: failed, seconds: Math.round((Date.now() - started) / 1000) });
  console.log(`${failed.length ? 'CAUGHT' : 'GAP   '} ${defect.id}: ${failed.length} failing test(s)`);
}
mkdirSync(path.join(E2E, 'reports'), { recursive: true });
writeFileSync(path.join(E2E, 'reports', shards > 1 ? `negative-controls-${shard}-of-${shards}.json` : 'negative-controls.json'), JSON.stringify({ ranAt: new Date().toISOString(), platform: process.platform, node: process.version, results }, null, 2));
const gaps = results.filter((r) => r.caughtBy === 0);
console.log(gaps.length ? `GAPS: ${gaps.map((g) => g.id).join(', ')}` : `All ${results.length} defects were caught.`);
process.exit(gaps.length ? 1 : 0);
