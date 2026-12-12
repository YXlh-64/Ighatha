import { defineConfig, devices } from '@playwright/test'

// Run through scripts/e2e.sh, which starts a disposable stack and injects the gateway fixture.
export default defineConfig({
  testDir: './e2e',
  timeout: 120_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [['list']],
  use: {
    baseURL: process.env.BASE_URL ?? 'http://localhost:8001',
    launchOptions: { executablePath: process.env.CHROMIUM_PATH },
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'] }, testMatch: /flow\.spec\.ts/ },
    { name: 'operations', use: { ...devices['Desktop Chrome'] }, testMatch: /contributions\.spec\.ts/ },
    { name: 'mapping', use: { ...devices['Desktop Chrome'] }, testMatch: /mapping\.spec\.ts/ },
    { name: 'assistant', use: { ...devices['Desktop Chrome'] }, testMatch: /assistant\.spec\.ts/ },
    { name: 'mobile', use: { ...devices['Pixel 5'] }, testMatch: /mobile\.spec\.ts/ },
  ],
})
