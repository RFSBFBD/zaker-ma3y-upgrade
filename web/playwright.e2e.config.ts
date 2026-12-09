import { defineConfig } from '@playwright/test';

// The end-to-end run drives the API that e2e/run.py starts (it serves the built web app itself), so there is no
// webServer here: the runner owns both processes and passes the base URL in.
export default defineConfig({
  testDir: './e2e',
  timeout: 240_000,
  expect: { timeout: 30_000 },
  workers: 1,
  retries: 0,
  reporter: [['list']],
  use: { baseURL: process.env.E2E_BASE, trace: 'retain-on-failure', screenshot: 'only-on-failure' },
});
