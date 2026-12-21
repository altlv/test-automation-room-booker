import { defineConfig, devices } from '@playwright/test';
import { defineBddConfig } from 'playwright-bdd';

// BDD: Gherkin features in business language (features/), steps reuse the e2e fixtures (steps/). bddgen writes
// the generated specs to .features-gen/; `npm test` runs it first.
const bddTestDir = defineBddConfig({ features: 'features/*.feature', steps: 'steps/*.ts', outputDir: '.features-gen' });

// Every test starts its own app process with a fresh DATA_DIR (support/fixtures.ts), so tests share no data and can
// run in any order and in parallel. No retries: a failure is a finding, not noise to retry away (same policy as the
// rest of the repo).
export default defineConfig({
  fullyParallel: true,
  forbidOnly: true,
  retries: 0,
  workers: process.env.CI ? 2 : undefined,
  timeout: 30_000,
  expect: { timeout: 5_000 },
  reporter: process.env.CI
    ? [['github'], ['list'], ['junit', { outputFile: 'reports/junit.xml' }], ['html', { outputFolder: 'reports/html', open: 'never' }]]
    : [['list'], ['junit', { outputFile: 'reports/junit.xml' }], ['html', { outputFolder: 'reports/html', open: 'never' }]],
  outputDir: 'reports/artifacts',
  use: {
    ...devices['Desktop Chrome'],
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    testIdAttribute: 'data-testid',
  },
  projects: [
    { name: 'e2e', testDir: './tests' },
    { name: 'bdd', testDir: bddTestDir },
    // The same browser tests in Firefox and WebKit (Safari's engine): npm run test:cross-browser.
    { name: 'firefox', testDir: './tests', use: { ...devices['Desktop Firefox'] } },
    { name: 'webkit', testDir: './tests', use: { ...devices['Desktop Safari'] } },
  ],
});
