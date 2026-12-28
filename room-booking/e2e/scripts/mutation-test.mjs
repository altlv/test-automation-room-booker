// Mutation testing of the page's JavaScript (static/js): how many randomly generated bugs do the Chromium browser tests
// and BDD scenarios notice? The Python side is scripts/mutation_test.py, which explains the idea.
//   node scripts/mutation-test.mjs --sample=60 --seed=1        (about a minute per bug)
// An audit of the tests, started by hand. It works on a temporary copy and never touches your files.
import { spawnSync } from 'node:child_process';
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, symlinkSync, unlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import ts from 'typescript';

const E2E = path.resolve(import.meta.dirname, '..');
const APP = path.resolve(E2E, '..');
const REPO = path.resolve(APP, '..');
const option = (name, fallback) => Number(process.argv.find((a) => a.startsWith(`--${name}=`))?.split('=')[1] ?? fallback);
const sample = option('sample', 60), seed = option('seed', 1);
const K = ts.SyntaxKind;
const SWAP = { [K.LessThanToken]: '<=', [K.LessThanEqualsToken]: '<', [K.GreaterThanToken]: '>=', [K.GreaterThanEqualsToken]: '>',
  [K.EqualsEqualsEqualsToken]: '!==', [K.ExclamationEqualsEqualsToken]: '===', [K.AmpersandAmpersandToken]: '||', [K.BarBarToken]: '&&',
  [K.MinusToken]: '+' };

function mutantsOf(file) {
  const source = readFileSync(path.join(APP, 'static', 'js', file), 'utf-8');
  const tree = ts.createSourceFile(file, source, ts.ScriptTarget.Latest, true, ts.ScriptKind.JS);
  const found = [];
  const add = (node, text, kind) => {
    const start = node.getStart(), end = node.getEnd();
    found.push({ file, line: tree.getLineAndCharacterOfPosition(start).line + 1, start, end, new: text, old: source.slice(start, end), kind });
  };
  const visit = (node, inFunction) => {
    if (ts.isBinaryExpression(node) && SWAP[node.operatorToken.kind]) add(node.operatorToken, SWAP[node.operatorToken.kind], 'operator');
    if (ts.isPrefixUnaryExpression(node) && node.operator === K.ExclamationToken) add(node, `(${node.operand.getText()})`, 'not removed');
    if ((ts.isIfStatement(node) || ts.isConditionalExpression(node))) {
      const test = ts.isIfStatement(node) ? node.expression : node.condition;
      if (!ts.isBinaryExpression(test) && !ts.isPrefixUnaryExpression(test)) add(test, `!(${test.getText()})`, 'condition turned round');
    }
    if (inFunction && ts.isNumericLiteral(node)) add(node, String(Number(node.text) + 1), 'number');
    if (inFunction && (node.kind === K.TrueKeyword || node.kind === K.FalseKeyword)) add(node, node.kind === K.TrueKeyword ? 'false' : 'true', 'true/false');
    if (inFunction && ts.isExpressionStatement(node)) add(node, ';', 'statement removed');
    if (inFunction && ts.isReturnStatement(node) && node.expression) add(node, 'return undefined;', 'returns nothing');
    const inner = inFunction || ts.isFunctionLike(node);
    ts.forEachChild(node, (child) => visit(child, inner));
  };
  visit(tree, false);
  return found;
}

function random(state) {           // mulberry32: the same seed always picks the same bugs
  return () => {
    state = (state + 0x6D2B79F5) | 0;
    let t = Math.imul(state ^ (state >>> 15), 1 | state);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const all = readdirSync(path.join(APP, 'static', 'js')).filter((f) => f.endsWith('.js')).sort().flatMap(mutantsOf);
const next = random(seed);
for (let i = all.length - 1; i > 0; i--) { const j = Math.floor(next() * (i + 1)); [all[i], all[j]] = [all[j], all[i]]; }
const chosen = all.slice(0, sample);
console.log(`${all.length} possible bugs; testing ${chosen.length} picked at random (seed ${seed})`);

const venv = path.join(REPO, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
const copy = mkdtempSync(path.join(tmpdir(), 'mutation-js-'));
const app = path.join(copy, 'room-booking'), e2e = path.join(app, 'e2e'), modules = path.join(e2e, 'node_modules');
const skip = new Set(['node_modules', 'reports', '.state', '__pycache__', '.features-gen', 'test-results']);
cpSync(APP, app, { recursive: true, filter: (from) => !skip.has(path.basename(from)) });
symlinkSync(path.join(E2E, 'node_modules'), modules, 'junction');
const run = (args) => spawnSync('npx', args, { cwd: e2e, encoding: 'utf-8', shell: true, maxBuffer: 64 * 1024 * 1024, timeout: 600_000,
  env: { ...process.env, PYTHON: process.env.PYTHON ?? (existsSync(venv) ? venv : undefined) } });
const suite = () => {
  const result = run(['playwright', 'test', '--project', 'e2e', '--project', 'bdd', '--reporter=line', '-x', '--trace=off']);
  return { ok: result.status === 0, first: /\n\s+1\) (.+)/.exec(result.stdout)?.[1].replace(/─+$/, '').trim() ?? '', out: result.stdout };
};
const began = Date.now();
try {
  run(['bddgen']);
  const clean = suite();
  if (!clean.ok) throw new Error(`The tests do not pass on the unchanged code, so a score would mean nothing:\n${clean.out.slice(-3000)}`);
  console.log(`Unchanged code: all tests pass (${Math.round((Date.now() - began) / 1000)} s).`);
  for (const [i, m] of chosen.entries()) {
    const file = path.join(app, 'static', 'js', m.file);
    const original = readFileSync(file, 'utf-8');
    writeFileSync(file, original.slice(0, m.start) + m.new + original.slice(m.end));
    const { ok, first } = suite();
    writeFileSync(file, original);
    Object.assign(m, { result: ok ? 'survived' : 'noticed', noticedBy: first });
    const short = (s) => s.replace(/\s+/g, ' ').slice(0, 100);
    console.log(`${i + 1}/${chosen.length} ${ok ? 'SURVIVED' : 'noticed '} ${m.file}:${m.line} [${m.kind}] ${short(m.old)}  ->  ${short(m.new)}`);
  }
} finally {
  unlinkSync(modules);             // the link only, never what it points to
  rmSync(copy, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
}
const noticed = chosen.filter((m) => m.result === 'noticed').length, n = chosen.length, p = noticed / n, z = 1.96;
const mid = p + (z * z) / (2 * n), half = z * Math.sqrt((p * (1 - p)) / n + (z * z) / (4 * n * n)), d = 1 + (z * z) / n;
const interval = [(mid - half) / d, (mid + half) / d];
const out = path.join(REPO, 'reports', 'mutation');
mkdirSync(out, { recursive: true });
writeFileSync(path.join(out, `mutation-js-seed${seed}.json`), JSON.stringify({ seed, possible: all.length, tested: n, noticed, interval95: interval,
  minutes: Math.round((Date.now() - began) / 60_000), mutants: chosen }, null, 1));
const pct = (x) => `${(x * 100).toFixed(1)}%`;
console.log(`Noticed ${noticed} of ${n} random bugs: ${pct(p)} (95 % interval ${pct(interval[0])} to ${pct(interval[1])})`);
