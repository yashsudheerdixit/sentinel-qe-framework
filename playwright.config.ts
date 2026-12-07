import fs from 'node:fs';
import path from 'node:path';
import { defineConfig, devices } from '@playwright/test';

const sutPort = process.env.SUT_PORT || '8000';
const sutBaseUrl = process.env.BASE_URL || `http://127.0.0.1:${sutPort}`;
const jsonReportFile = process.env.PLAYWRIGHT_JSON_OUTPUT_NAME || 'reports/playwright-results.json';

function resolvePythonExecutable(): string {
  if (process.env.PYTHON_BIN) {
    return process.env.PYTHON_BIN;
  }
  const winVenv = path.resolve(__dirname, '.venv', 'Scripts', 'python.exe');
  if (fs.existsSync(winVenv)) {
    return winVenv;
  }
  const unixVenv = path.resolve(__dirname, '.venv', 'bin', 'python');
  if (fs.existsSync(unixVenv)) {
    return unixVenv;
  }
  return process.platform === 'win32' ? 'python' : 'python3';
}

const pythonExe = resolvePythonExecutable();

export default defineConfig({
  testDir: './tests',
  fullyParallel: false,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  workers: 1,
  timeout: 30_000,
  expect: {
    timeout: 7_500,
  },
  reporter: [
    ['list'],
    ['html', { outputFolder: 'reports/playwright-html', open: 'never' }],
    ['json', { outputFile: jsonReportFile }],
    ['junit', { outputFile: 'reports/playwright-junit.xml' }],
  ],
  use: {
    baseURL: sutBaseUrl,
    trace: 'on-first-retry',
    screenshot: 'only-on-failure',
    video: 'on-first-retry',
    actionTimeout: 10_000,
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
    {
      name: 'firefox',
      use: { ...devices['Desktop Firefox'] },
    },
  ],
  webServer: process.env.SKIP_WEBSERVER === '1'
    ? undefined
    : {
        command: `"${pythonExe}" -m uvicorn sut.app:app --host 127.0.0.1 --port ${sutPort}`,
        url: `${sutBaseUrl}/health`,
        reuseExistingServer: !process.env.CI,
        timeout: 30_000,
        env: {
          ...process.env,
          CHAOS_MODE: process.env.CHAOS_MODE || 'none',
        },
      },
});
