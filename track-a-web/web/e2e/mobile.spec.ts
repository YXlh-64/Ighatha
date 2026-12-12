import { expect, test } from '@playwright/test'
import { login, trackOrigins } from './env'

// Mobile layout in Arabic RTL: readable form, isolated IDs, card-style inbox, no horizontal scroll.
test('mobile RTL request form and inbox', async ({ page, baseURL }) => {
  const offOrigin = trackOrigins(page, baseURL!)
  await page.goto('/')
  await page.evaluate(() => localStorage.setItem('lang', 'ar'))
  await page.reload()
  await expect(page.locator('html')).toHaveAttribute('dir', 'rtl')
  await page.locator('.hero-actions a').first().click()
  await expect(page.getByRole('heading', { name: 'طلب مساعدة' })).toBeVisible()
  const textarea = page.getByLabel('ماذا تحتاج؟')
  await textarea.fill('Il nous faut 2 couvertures stp')
  // Mixed text: browser picks direction from content (dir=auto).
  await expect(textarea).toHaveAttribute('dir', 'auto')
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(overflow).toBeLessThanOrEqual(1)

  // Empty submission is blocked by the browser (required), text is never lost on failure.
  await page.route('**/api/v1/intake/requests', (r) => r.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ code: 'database_unavailable', message: 'down', correlation_id: 'x' }) }))
  await page.getByTestId('send-raw').click()
  await expect(page.getByText('لم يتأكد إرسال طلبك')).toBeVisible()
  await expect(textarea).toHaveValue('Il nous faut 2 couvertures stp')
  await page.unroute('**/api/v1/intake/requests')
  await page.getByRole('button', { name: 'إعادة المحاولة' }).click()
  await expect(page.getByRole('heading', { name: 'تم استلام طلبك' })).toBeVisible()
  const ref = page.locator('.receipt bdi')
  await expect(ref).toHaveAttribute('dir', 'ltr')

  // Coordinator inbox renders as cards on a narrow screen.
  await page.evaluate(() => localStorage.setItem('lang', 'en'))
  await login(page, 'coord')
  await expect(page.locator('.request-map')).toBeVisible()
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width)
  await page.getByRole('button',{name:'Menu',exact:true}).click()
  await page.getByRole('link',{name:'Inbox',exact:true}).click()
  await expect(page.locator('table.inbox thead')).toBeHidden()
  await expect(page.locator('table.inbox tbody tr').first()).toBeVisible()
  const overflow2 = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(overflow2).toBeLessThanOrEqual(1)
  expect(offOrigin).toEqual([])
})
