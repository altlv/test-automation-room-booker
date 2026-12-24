// Switch one known defect on while you practise (EXERCISES.md), and off again. Nothing runs this for you: it is only
// for exercises, on your own copy.
//   npm run practice -- mystery 3        a hidden defect: find it yourself
//   npm run practice -- start <id>       a named defect: does your test catch it?
//   npm run practice -- status | reveal | stop
import { existsSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { APP, DEFECTS, withDefect } from './defects.mjs';

// Spoilers! These are the answers to the mystery exercises.
const MYSTERIES = ['audit-shows-ids', 'check-in-always-offered', 'support-reply-not-notified', 'sign-out-keeps-drafts', 'overlap-not-checked'];
const STATE = path.join(import.meta.dirname, '..', '.practice.json');
const [command, arg] = process.argv.slice(2);
const active = existsSync(STATE) ? JSON.parse(readFileSync(STATE, 'utf-8')) : null;
const name = (state) => (state.mystery ? `mystery ${state.mystery}` : state.id);

function fail(message) {
  console.error(message);
  process.exit(1);
}

function start(id, mystery) {
  if (active) fail(`${name(active)} is still on. Switch it off first: npm run practice -- stop`);
  const defect = DEFECTS.find((d) => d.id === id);
  if (!defect) fail(`No defect called "${id ?? ''}". The exercise gives the name to use.`);
  const file = path.join(APP, defect.file);
  const original = readFileSync(file, 'utf-8');
  const planted = withDefect(defect, original);
  writeFileSync(STATE, JSON.stringify({ id, mystery, file: defect.file, original, planted }));   // first, so stop always works
  writeFileSync(file, planted);
  console.log(`${mystery ? `Mystery ${mystery}` : id} is on. If the app is running, restart it and reload the page.\nWhen you are done: npm run practice -- stop`);
}

switch (command) {
  case 'start':
    start(arg);
    break;
  case 'mystery':
    if (!MYSTERIES[Number(arg) - 1]) fail(`Choose a mystery from 1 to ${MYSTERIES.length}.`);
    start(MYSTERIES[Number(arg) - 1], Number(arg));
    break;
  case 'stop': {
    if (!active) { console.log('No practice defect is on.'); break; }
    const file = path.join(APP, active.file);
    const now = readFileSync(file, 'utf-8');
    // Never overwrite the learner's own edits.
    if (now !== active.planted && now !== active.original) {
      fail(`${active.file} was edited while the defect was on, so I left it alone. Undo the defect by hand (git diff shows it), then delete e2e/.practice.json.`);
    }
    writeFileSync(file, active.original);
    rmSync(STATE);
    console.log(`${name(active)} is off; the app is back to normal. If it is running, restart it and reload the page.`);
    break;
  }
  case 'reveal':
    if (!active) fail('No practice defect is on.');
    console.log(`${active.id}: ${DEFECTS.find((d) => d.id === active.id).what}\nFile: room-booking/${active.file}`);
    break;
  case 'status':
    console.log(active ? `${name(active)} is on.` : 'No practice defect is on.');
    break;
  default:
    fail('Use: npm run practice -- mystery <1-5> | start <defect> | status | reveal | stop');
}
