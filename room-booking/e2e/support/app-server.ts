import { spawn, spawnSync, type ChildProcess } from 'node:child_process';
import { existsSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';

export const APP_DIR = path.resolve(import.meta.dirname, '..', '..');
/** The app's clock is frozen here for every test: Monday 4 January 2027, 08:00, so "today" and "past" are stable. */
export const APP_NOW = '2027-01-04T08:00';
export const TODAY = '2027-01-04';

function python(): string {
  if (process.env.PYTHON) return process.env.PYTHON;
  const venv = path.resolve(APP_DIR, '..', '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
  return existsSync(venv) ? venv : process.platform === 'win32' ? 'python' : 'python3';
}

/** One app process with its own DATA_DIR, the test API on and the clock frozen. */
export class AppServer {
  private child?: ChildProcess;
  private output: string[] = [];
  readonly dataDir = mkdtempSync(path.join(tmpdir(), 'rb-e2e-'));
  port = 0;

  get baseURL() { return `http://127.0.0.1:${this.port}`; }
  get log() { return this.output.join(''); }

  private env(): NodeJS.ProcessEnv {
    return { ...process.env, DATA_DIR: this.dataDir, HOST: '127.0.0.1', PORT: '0', ENABLE_TEST_API: '1',
      APP_NOW, PYTHONUNBUFFERED: '1', PYTHONDONTWRITEBYTECODE: '1' };
  }

  async start(profile = 'empty') {
    const reset = spawnSync(python(), ['run.py', '--reset', '--profile', profile], { cwd: APP_DIR, env: this.env(), encoding: 'utf-8' });
    if (reset.status !== 0) throw new Error(`reset failed: ${reset.stderr || reset.stdout}`);
    this.child = spawn(python(), ['run.py'], { cwd: APP_DIR, env: this.env(), stdio: ['ignore', 'pipe', 'pipe'] });
    this.child.stdout?.on('data', (d) => this.output.push(String(d)));
    this.child.stderr?.on('data', (d) => this.output.push(String(d)));
    const deadline = Date.now() + 20_000;
    while (Date.now() < deadline) {
      if (this.child.exitCode !== null) throw new Error(`app exited early:\n${this.log}`);
      // The system picks the port and the app prints it once it listens. Picking one here first left a second in which
      // another test's server could take it: that server answered in this one's place, then stopped mid-test (E-25).
      const announced = /Room Booking on http:\/\/127\.0\.0\.1:(\d+) /.exec(this.log);
      if (announced) {
        this.port = Number(announced[1]);
        const res = await fetch(`${this.baseURL}/api/v1/health`);
        if (res.ok) return;
      }
      await new Promise((r) => setTimeout(r, 100));
    }
    throw new Error(`app did not become healthy in 20 s:\n${this.log}`);
  }

  async stop() {
    if (this.child && this.child.exitCode === null) {
      const exited = new Promise((r) => this.child!.once('exit', r));
      this.child.kill();
      await Promise.race([exited, new Promise((r) => setTimeout(r, 5_000))]);
    }
    rmSync(this.dataDir, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
  }
}
