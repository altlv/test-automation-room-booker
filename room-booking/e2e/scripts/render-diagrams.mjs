// Render every ```mermaid block in ../ARCHITECTURE.md to docs/architecture/<NN>-<heading>.svg.
// Uses the mermaid library inside Playwright's Chromium (already installed for the tests), so it needs no other tool.
// Exits 1 if any block fails to parse or render, so a broken diagram cannot pass unnoticed.
// Usage (from e2e/): npm run diagrams
import { chromium } from '@playwright/test';
import { mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import path from 'node:path';

const APP = path.resolve(import.meta.dirname, '..', '..');
const SOURCE = path.join(APP, 'ARCHITECTURE.md');
const OUT = path.join(APP, 'docs', 'architecture');
const MERMAID = path.resolve(import.meta.dirname, '..', 'node_modules', 'mermaid', 'dist', 'mermaid.min.js');

const slug = (text) => text.toLowerCase().replace(/^\d+[a-z]?\.\s*/, '').replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
const blocks = [];
let heading = 'diagram';
const lines = readFileSync(SOURCE, 'utf-8').replace(/\r\n/g, '\n').split('\n');
for (let i = 0; i < lines.length; i += 1) {
  const h = lines[i].match(/^#{2,3} (.+)/);
  if (h) heading = h[1];
  if (lines[i].trim() === '```mermaid') {
    const body = [];
    for (i += 1; lines[i].trim() !== '```'; i += 1) body.push(lines[i]);
    // Short names: Windows limits whole paths to 260 characters, and clones often sit in deep folders.
    blocks.push({ name: `${String(blocks.length + 1).padStart(2, '0')}-${slug(heading).split('-').slice(0, 3).join('-')}`, code: body.join('\n') });
  }
}

mkdirSync(OUT, { recursive: true });
for (const old of readdirSync(OUT).filter((f) => f.endsWith('.svg'))) rmSync(path.join(OUT, old));
const browser = await chromium.launch();
const page = await browser.newPage();
await page.setContent('<!doctype html><html><body></body></html>');
await page.addScriptTag({ path: MERMAID });
await page.evaluate(() => window.mermaid.initialize({ startOnLoad: false, securityLevel: 'strict', theme: 'default' }));
const failures = [];
for (const [index, block] of blocks.entries()) {
  try {
    const svg = await page.evaluate(async ({ id, code }) => {
      await window.mermaid.parse(code);
      return (await window.mermaid.render(id, code)).svg;
    }, { id: `d${index}`, code: block.code });
    writeFileSync(path.join(OUT, `${block.name}.svg`), svg);
    console.log(`ok   ${block.name}.svg`);
  } catch (error) {
    failures.push(block.name);
    console.log(`FAIL ${block.name}: ${String(error.message || error).split('\n').slice(0, 3).join(' ')}`);
  }
}
await browser.close();
console.log(failures.length ? `${failures.length} of ${blocks.length} diagrams failed` : `All ${blocks.length} diagrams rendered to docs/architecture/`);
process.exit(failures.length ? 1 : 0);
