import { defineConfig } from '@playwright/test';

const executablePath = process.env.CAMPUS_CHROMIUM_PATH;

export default defineConfig({
  testDir: './e2e',
  use: {
    baseURL: process.env.CAMPUS_E2E_URL || 'http://localhost:8080',
    trace: 'retain-on-failure',
    launchOptions: executablePath ? { executablePath } : {},
  },
});
