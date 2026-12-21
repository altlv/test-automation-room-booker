// Lint for the browser and BDD tests. The Playwright rules catch the habits that make UI tests flaky before they
// reach CI: a one-shot read of the page instead of a retrying assertion, a missing await, a fixed sleep, a
// focused or skipped test. (The first CI run failed on Windows because of exactly such a one-shot read.)
import js from '@eslint/js';
import playwright from 'eslint-plugin-playwright';
import tseslint from 'typescript-eslint';

export default tseslint.config(
  { ignores: ['node_modules/**', 'reports/**', '.features-gen/**', 'support/agent-polyfill.js'] },
  {
    files: ['**/*.ts', '**/*.mjs'],
    extends: [js.configs.recommended, ...tseslint.configs.recommended],
    languageOptions: { globals: { console: 'readonly', process: 'readonly', fetch: 'readonly', window: 'readonly', document: 'readonly', navigator: 'readonly', setTimeout: 'readonly' } },
    rules: {
      '@typescript-eslint/no-explicit-any': 'off', // page.evaluate() reaches into untyped browser globals
    },
  },
  {
    files: ['tests/**/*.ts', 'steps/**/*.ts', 'support/**/*.ts'],
    ...playwright.configs['flat/recommended'],
    rules: {
      ...playwright.configs['flat/recommended'].rules,
      'playwright/prefer-web-first-assertions': 'error',
      'playwright/no-wait-for-timeout': 'error',
      'playwright/missing-playwright-await': 'error',
      'playwright/no-focused-test': 'error',
      'playwright/no-skipped-test': 'error',
      'playwright/no-conditional-in-test': 'off', // loops over roles and pages are deliberate
      'playwright/expect-expect': ['error', { assertFunctionNames: ['expectSecurityHeaders', 'scan', 'settled'] }],
      // prefer-web-first-assertions misses reads like evaluateAll(), which caused the first CI failure: a one-shot
      // expect(await <read the page>) must be expect.poll(...) or a web-first assertion, or say why it is one-shot.
      'no-restricted-syntax': ['error', {
        selector: "CallExpression[callee.name='expect'] > AwaitExpression > CallExpression[callee.property.name=/^(evaluate|evaluateAll|innerHTML|innerText|textContent|inputValue|getAttribute|count|isVisible|isHidden|isChecked|isEnabled|content)$/]",
        message: 'One-shot read of the page: use expect.poll(() => ...) or a web-first assertion, so the check waits for the page.',
      }],
    },
  },
  {
    // playwright-bdd steps and fixture helpers run inside a test, but the rule cannot see that.
    files: ['steps/**/*.ts', 'support/**/*.ts'],
    rules: { 'playwright/no-standalone-expect': 'off' },
  },
);
