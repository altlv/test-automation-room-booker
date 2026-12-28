// Lint for the app's own pages (../static/js), run from room-booking/ by "npm run lint". The browser's globals are listed one
// by one on purpose: every element with an id is a global too, so a forgotten import of toast() would find <div id="toast">
// and fail only when it is called.
import js from '@eslint/js';

const BROWSER = ['window', 'document', 'location', 'localStorage', 'navigator', 'fetch', 'console', 'setTimeout', 'clearTimeout', 'URLSearchParams',
  'URL', 'CustomEvent', 'AbortController', 'Intl', 'crypto', 'HTMLInputElement'];

export default [{
  files: ['static/js/**/*.js'],
  languageOptions: { ecmaVersion: 2024, sourceType: 'module', globals: Object.fromEntries(BROWSER.map((name) => [name, 'readonly'])) },
  rules: { ...js.configs.recommended.rules, 'no-useless-assignment': 'off' },
}];
