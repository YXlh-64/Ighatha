import { expect, type Page } from '@playwright/test'

export function testPassword(): string {
  const password = process.env.BROWSER_TEST_PASSWORD
  if (!password) throw new Error('Run scripts/e2e.sh or the PostgreSQL browser tests.')
  return password
}

export async function login(page: Page, user: string) {
  await page.goto('/#/login')
  // Tests address controls by their English labels.
  await page.evaluate(() => localStorage.setItem('lang', 'en'))
  await page.reload()
  await page.getByLabel('Login').fill(user)
  await page.getByLabel('Password',{exact:true}).fill(testPassword())
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.locator('.staff-header')).toBeVisible()
}

export async function logout(page: Page) {
  if (await page.locator('.adm-profile-trigger').isVisible()) {
    await page.locator('.adm-profile-trigger').click()
    await page.getByRole('menuitem', { name: 'Sign out' }).click()
  } else {
    await page.getByRole('button', { name: 'Sign out' }).click()
  }
  await expect(page).toHaveURL(/#\/$/)
  await expect(page.getByRole('link', { name: 'Sign in', exact:true })).toBeVisible()
}

/** Record every request the browser makes so tests can assert it stays on the app origin. */
export function trackOrigins(page: Page, baseURL: string) {
  const offOrigin: string[] = []
  const origin = new URL(baseURL).origin
  page.on('request', (r) => {
    const u = r.url()
    if (!u.startsWith(origin) && !u.startsWith('data:') && !u.startsWith('blob:')) offOrigin.push(u)
  })
  return offOrigin
}
