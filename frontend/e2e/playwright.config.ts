// End-to-end tests of the built app against the kinematic toy engine, in headless Chromium.
// Run from the repository with `npm --prefix frontend run build` then `npm --prefix frontend run e2e`.
// The backend's environment (backend/.venv) must exist; the server is started here and stopped after. It runs in a
// temporary copy of the app (server.mjs), so the tests write no runs, notebooks or circuits into this checkout.
import {defineConfig, devices} from '@playwright/test';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';

const ROOT = fileURLToPath(new URL('../..', import.meta.url));
// The copy's folder. The test processes inherit it (helpers.ts reads it).
process.env.E2E_ROOT ??= join(
  tmpdir(),
  `connectarium-e2e-${process.pid}-${Date.now().toString(36)}`,
);
// E2E_PORT runs a second copy of the suite beside one already on 8199.
const PORT = Number(process.env.E2E_PORT ?? 8199);

export default defineConfig({
  testDir: '.',
  outputDir: 'test-results',
  // One simulation per server: tests share it, so they run one at a time.
  workers: 1,
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  retries: 0,
  timeout: 90_000,
  expect: {timeout: 15_000},
  reporter: process.env.CI
    ? [['list'], ['html', {open: 'never', outputFolder: 'playwright-report'}]]
    : [['list']],
  use: {
    ...devices['Desktop Chrome'],
    baseURL: `http://127.0.0.1:${PORT}`,
    headless: true,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  // Chromium comes from PLAYWRIGHT_BROWSERS_PATH (here /opt/pw-browsers) or `npx playwright install`.
  webServer: {
    command: `node frontend/e2e/server.mjs "${process.env.E2E_ROOT}" ${PORT}`,
    cwd: ROOT,
    url: `http://127.0.0.1:${PORT}/api/health`,
    reuseExistingServer: false,
    timeout: 120_000,
    gracefulShutdown: {signal: 'SIGTERM', timeout: 20_000}, // time to stop the app and delete the copy
    stdout: 'pipe',
    stderr: 'pipe',
  },
});
