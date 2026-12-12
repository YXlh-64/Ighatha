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
  await expect(page.getByRole('dialog')).toBeVisible()
  await page.getByRole('link',{name:'Inbox',exact:true}).click()
  await expect(page.getByRole('dialog')).toBeHidden()
  await expect(page.locator('table.inbox thead')).toBeHidden()
  await expect(page.locator('table.inbox tbody tr').first()).toBeVisible()
  const overflow2 = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(overflow2).toBeLessThanOrEqual(1)
  expect(offOrigin).toEqual([])
})
test('responsive verse and deliberate account entry points', async ({page}) => {
  await page.goto('/')
  const verse = page.locator('.verse svg')
  const supplied = 'وَمَثَلُ الَّذِينَ يُنفِقُونَ أَمْوَالَهُمُ ابْتِغَاءَ مَرْضَاتِ اللَّهِ وَتَثْبِيتًا مِّنْ أَنفُسِهِمْ كَمَثَلِ جَنَّةٍ بِرَبْوَةٍ أَصَابَهَا وَابِلٌ'
  await expect(verse).toHaveAttribute('aria-label', supplied)
  await expect(verse.locator('text')).toHaveText('﴿' + supplied + '﴾')
  await expect(page.locator('.meaning p')).toHaveText(
    'And those who spend their wealth to please Allah and strengthen their own faith are like a garden on a hill watered by heavy rain…',
  )
  await page.evaluate(() => document.fonts.ready)
  for (const width of [320, 610, 1280]) {
    await page.setViewportSize({width, height: 840})
    const bounds = await verse.locator('text').evaluate((line) => {
      const box = line.getBoundingClientRect()
      const svg = line.closest('svg')!.getBoundingClientRect()
      return {
        centered: Math.abs(box.left + box.width / 2 - window.innerWidth / 2) < 2,
        fits: box.left >= svg.left && box.right <= svg.right && box.top >= svg.top && box.bottom <= svg.bottom,
      }
    })
    expect(bounds).toEqual({centered: true, fits: true})
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
  }
  await page.locator('.public-header [href="#/login"]').click()
  await expect(page.locator('input[autocomplete=current-password]')).toBeVisible()
  await expect(page.locator('input[autocomplete=name]')).toHaveCount(0)
  await page.locator('.auth [href="#/register"]').click()
  await expect(page.locator('input[autocomplete=new-password]')).toBeVisible()
  await page.locator('.auth [href="#/association"]').click()
  await expect(page.locator('form')).toHaveCount(0)
  await page.locator('.auth [href="#/register?association=1"]').click()
  await expect(page.locator('input[autocomplete=name]')).toBeVisible()
  await expect(page.locator('form select')).toHaveCount(0)
  await expect(page.locator('.auth [href="#/login?association=1"]')).toBeVisible()
  await page.locator('.public-header [href="#/login?association=1"]').click()
  await expect(page).toHaveURL(/#\/login\?association=1$/)
  await expect(page.locator('input[autocomplete=current-password]')).toBeVisible()
})
test('workspace switching stays in the phone menu and closes it after navigation', async ({page}) => {
  await login(page, 'admin')
  await page.locator('.staff-header .language').click()
  await page.locator('.staff-header .toggle-nav').click()
  const drawer = page.getByRole('dialog')
  await expect(drawer).toHaveCSS('background-color', 'rgb(255, 255, 255)')
  const switcher = drawer.getByRole('combobox', { name: 'مساحة العمل' })
  await expect(switcher).toHaveValue('admin')
  await switcher.selectOption('personal')
  await expect(drawer).toBeHidden()
  await expect(page.locator('.welcome')).toBeVisible()
  await page.locator('.staff-header .toggle-nav').click()
  await switcher.selectOption('admin')
  await expect(drawer).toBeHidden()
  await expect(page.locator('.administration')).toBeVisible()
})
