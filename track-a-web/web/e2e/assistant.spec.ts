import { expect, test } from '@playwright/test'
import { login } from './env'

test('query all authorized warehouses from the coordinator chat', async ({ page }) => {
  await login(page, 'coord')
  await page.getByRole('link', { name: 'Wabel assistant', exact: true }).click()
  const chat = page.getByRole('region', { name: 'Wabel assistant' })
  await expect(chat.getByRole('combobox')).toHaveCount(0)
  await chat.getByRole('textbox').fill('inventory')
  await chat.getByRole('button', { name: 'Send', exact: true }).click()
  await expect(chat.getByRole('log')).toContainText('Across 2 warehouses')
  await expect(chat.getByRole('log')).toContainText('Water kit')
})

test('review and submit a multilingual donation through the existing form', async ({ page }) => {
  const requests: string[] = []
  page.on('request', (r) => {
    if (r.method() === 'POST' && new URL(r.url()).pathname === '/api/v1/donations') requests.push(r.url())
  })
  await login(page, 'vol.atlas')
  await page.getByRole('link', { name: 'Wabel assistant', exact: true }).click()
  const chat = page.getByRole('region', { name: 'Wabel assistant' })
  const text = 'عندي 50 قارورة ماء و20 بطانية جديدة، نقدر نوصلهم غدوة لباب الزوار.'
  await chat.getByLabel('Message Wabel in any language').fill(text)
  await chat.getByRole('button', { name: 'Send', exact: true }).click()
  await expect(chat.getByText('Editable draft')).toBeVisible()
  await chat.getByRole('button', { name: 'Review in donation form' }).click()
  const form = page.locator('#offer form')
  await expect(form.locator('select[name$=item]').first().locator('option:checked')).toHaveText(
    'Water bottle · bottle',
  )
  await expect(form.locator('input[name$=qty]').first()).toHaveValue('50')
  await expect(form.locator('input[name$=qty]').nth(1)).toHaveValue('20')
  await expect(form.locator('input[name=location]')).toHaveValue('باب الزوار')
  await form.locator('select[name$=condition]').first().selectOption('new')
  await form.locator('input[name$=qty]').first().fill('48')
  await form.getByRole('button', { name: 'Review offer' }).click()
  await expect(form.getByRole('list')).toContainText('48')
  expect(requests).toHaveLength(0)
  await form.getByRole('button', { name: 'Submit donation offer' }).click()
  await expect(page.locator('article[id^=donation-]').first()).toContainText('48')
  expect(requests).toHaveLength(1)
  await page.getByRole('link', { name: 'Wabel assistant', exact: true }).click()
  await chat.getByRole('button', { name: 'My donations', exact: true }).click()
  await expect(chat.getByText('Workspace records')).toBeVisible()
  await chat.getByRole('button', { name: 'Open record' }).first().click()
  await expect(page).toHaveURL(/record=/)
  await expect(page.locator('article[id^=donation-]')).toHaveCount(1)
})

test('Arabic mobile launcher opens the chat page and returns to the workspace', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 780 })
  await login(page, 'vol.amel')
  await page.locator('.staff-header .language').click()
  const launcher = page.getByRole('link', { name: 'مساعد وابل', exact: true })
  const bounds = await launcher.boundingBox()
  expect(bounds).toBeTruthy()
  expect(360 - bounds!.x - bounds!.width).toBeLessThanOrEqual(20)
  expect(780 - bounds!.y - bounds!.height).toBeLessThanOrEqual(20)
  await launcher.click()
  await expect(page).toHaveURL(/#\/assistant$/)
  const chat = page.getByRole('region', { name: 'مساعد وابل' })
  await expect(chat.getByRole('heading', { level: 1 })).toBeFocused()
  await expect(launcher).toHaveCount(0)
  await chat.getByRole('button', { name: 'تبرعاتي', exact: true }).click()
  await expect(chat.getByText('سجلات مساحة العمل')).toBeVisible()
  await expect(page.locator('html')).toHaveAttribute('dir', 'rtl')
  expect(await chat.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBeTruthy()
  const composer = await chat.getByRole('textbox').boundingBox()
  expect(composer!.y + composer!.height).toBeLessThanOrEqual(780)
  expect(composer!.y).toBeGreaterThan(550)
  if (process.env.RELIEF_EVIDENCE)
    await page.screenshot({ path: process.env.RELIEF_EVIDENCE + '/assistant-ar.png' })
  await page.locator('.staff-header .language').click()
  const englishChat = page.getByRole('region', { name: 'Wabel assistant' })
  await expect(englishChat.getByRole('log')).toContainText('تبرعاتي')
  await expect(englishChat.getByRole('textbox')).toHaveAttribute(
    'placeholder',
    'Message Wabel in any language',
  )
  await page.locator('.staff-header .language').click()
  await chat.getByRole('button', { name: 'محادثة جديدة' }).click()
  await expect(chat.getByText('سجلات مساحة العمل')).toHaveCount(0)
  await chat.getByRole('link', { name: 'العودة إلى مساحة العمل' }).click()
  await expect(chat).toHaveCount(0)
  await expect(launcher).toBeFocused()
})

test('English donation, quantity correction and handover confirmation', async ({ page }) => {
  await login(page, 'vol.amel')
  await page.getByRole('link', { name: 'Wabel assistant', exact: true }).click()
  const panel = page.getByRole('region', { name: 'Wabel assistant' })
  const input = panel.getByLabel('Message Wabel in any language')
  const start = Date.now()
  async function ask(message: string) {
    await input.fill(message)
    const response = page.waitForResponse((r) => r.url().endsWith('/assistant/chat'))
    await input.press('Enter')
    expect((await response).ok()).toBe(true)
  }
  await input.fill('First line')
  await input.press('Shift+Enter')
  await expect(input).toHaveValue('First line\n')
  await expect(panel.getByRole('log')).toHaveCount(0)
  await ask('I can donate ten new blankets and three new tents.')
  await expect(panel.getByText('Editable draft', { exact: true })).toBeVisible()
  if (process.env.RELIEF_EVIDENCE)
    await page.screenshot({ path: process.env.RELIEF_EVIDENCE + '/assistant-en.png' })
  await ask('Actually, change blankets to 12')
  await ask('I can deliver to Training Desk tomorrow morning')
  const questions = panel.getByRole('log').locator('.chat-question')
  await expect(questions).toHaveText([
    'I can donate ten new blankets and three new tents.',
    'Actually, change blankets to 12',
    'I can deliver to Training Desk tomorrow morning',
  ])
  await expect(panel.getByRole('button', { name: 'Review in donation form' })).toHaveCount(1)
  await panel.getByRole('button', { name: 'Review in donation form' }).click()
  const form = page.locator('#offer form')
  await expect(form.getByLabel('Quantity', { exact: true }).first()).toHaveValue('12')
  await expect(form.getByLabel('Quantity', { exact: true }).last()).toHaveValue('3')
  await expect(form.getByLabel('Handover location')).toHaveValue('Training Desk')
  await expect(form.getByLabel('Available dates and times')).toHaveValue(/tomorrow morning/)
  await form.getByRole('button', { name: 'Review offer', exact: true }).click()
  await form.getByRole('button', { name: 'Submit donation offer' }).click()
  await expect(page.locator('article[id^=donation-]').first()).toContainText('Training Desk')
  console.log('English assisted donation with one correction, elapsed milliseconds', Date.now() - start)
})

test('English availability draft opens the editable profile and only saves on request', async ({ page }) => {
  await login(page, 'vol.atlas')
  let writes = 0
  page.on('request', (r) => {
    if (r.method() === 'PATCH' && r.url().endsWith('/volunteers/me')) writes++
  })
  await page.getByRole('link', { name: 'Wabel assistant', exact: true }).click()
  const chat = page.getByRole('region', { name: 'Wabel assistant' })
  await chat.getByRole('textbox').fill('I am unavailable until 2027-01-03 17:30')
  await chat.getByRole('button', { name: 'Send', exact: true }).click()
  await chat.getByRole('button', { name: 'Review in form', exact: true }).click()
  await expect(page).toHaveURL(/tasks\?section=profile/)
  await expect(page.locator('#profile select[name=available]')).toHaveValue('false')
  await expect(page.locator('#profile input[name=until]')).not.toHaveValue('')
  expect(writes).toBe(0)
  await page.locator('#profile').getByRole('button', { name: 'Save', exact: true }).click()
  await expect.poll(() => writes).toBe(1)
})

test('compare manual and assisted entry of the same English offer', async ({ page }) => {
  await login(page, 'vol.atlas')
  const form = page.locator('#offer form')
  const samples: { mode: string; interactions: number; elapsed_ms: number }[] = []
  const bodies: object[] = []
  page.on('request', (r) => {
    if (r.method() === 'POST' && new URL(r.url()).pathname === '/api/v1/donations')
      bodies.push(r.postDataJSON())
  })
  for (const mode of ['manual', 'assisted']) {
    const start = Date.now()
    let interactions = 0
    if (mode === 'manual') {
      if (!(await form.isVisible())) {
        await page.getByRole('tab', { name: /Donate physical resources/ }).click()
        interactions++
      }
      await form.locator('select[name$=item]').selectOption({ label: 'Blanket · piece' })
      interactions++
      await form.getByLabel('Quantity', { exact: true }).fill('4')
      interactions++
      await form.getByLabel('Handover location').fill('Training Desk')
      interactions++
      await form.getByLabel('Available dates and times').fill('Friday morning')
      interactions++
    } else {
      await page.getByRole('link', { name: 'Wabel assistant', exact: true }).click()
      interactions++
      const chat = page.getByRole('region', { name: 'Wabel assistant' })
      await chat
        .getByRole('textbox')
        .fill('I can donate 4 new blankets, I can deliver to Training Desk Friday morning.')
      interactions++
      await chat.getByRole('button', { name: 'Send', exact: true }).click()
      interactions++
      await chat.getByRole('button', { name: 'Review in donation form' }).click()
      interactions++
      await form.getByRole('button', { name: 'Review offer', exact: true }).click()
      interactions++
    }
    const saved = page.waitForResponse(
      (r) => r.url().endsWith('/donations') && r.request().method() === 'POST',
    )
    await form.getByRole('button', { name: 'Submit donation offer' }).click()
    interactions++
    expect((await saved).status()).toBe(201)
    samples.push({ mode, interactions, elapsed_ms: Date.now() - start })
  }
  expect(bodies).toHaveLength(2)
  expect(bodies[0]).toEqual(bodies[1])
  console.log('Synthetic browser comparison', JSON.stringify(samples))
})

test('direct chat links respect sign-in and feature availability', async ({ page }) => {
  await page.goto('/#/assistant')
  await expect(page).toHaveURL(/#\/login$/)
  await login(page, 'vol.atlas')
  await page.goto('/#/assistant')
  await expect(page.getByRole('heading', { name: 'Wabel assistant' })).toBeVisible()
  await page.reload()
  await page.getByRole('link', { name: 'Back to workspace' }).click()
  await expect(page).toHaveURL(/#\/personal$/)
  await page.route('**/api/v1/assistant/capabilities*', (route) =>
    route.fulfill({ json: { enabled: false } }),
  )
  await page.goto('/#/assistant')
  await expect(page.getByRole('heading', { name: 'Assistant unavailable' })).toBeVisible()
  await expect(page.getByRole('textbox')).toHaveCount(0)
  await page.getByRole('link', { name: 'Back to workspace' }).click()
  await expect(page.getByRole('link', { name: 'Wabel assistant', exact: true })).toHaveCount(0)
})

test('admin can draft a personal donation from the dashboard', async ({ page }) => {
  await login(page, 'admin')
  const rail = page.locator('.sidebar')
  await rail.getByRole('link', { name: 'My contributions' }).click()
  await page.getByRole('link', { name: 'Wabel assistant', exact: true }).click()
  const chat = page.getByRole('region', { name: 'Wabel assistant' })
  await chat.getByRole('textbox').fill('I can donate 4 new blankets, I can deliver to Training Desk Friday morning.')
  await chat.getByRole('button', { name: 'Send', exact: true }).click()
  await chat.getByRole('button', { name: 'Review in donation form' }).click()
  await expect(page.locator('#offer form').getByLabel('Quantity', { exact: true })).toHaveValue('4')
  await expect(rail.getByRole('link', { name: 'Associations', exact: true })).toBeVisible()
})

test('warehouse transfer draft opens the proposal with both sites and quantity', async ({ page }) => {
  await login(page, 'store.atlas')
  await page.getByRole('link', { name: 'Wabel assistant', exact: true }).click()
  const chat = page.getByRole('region', { name: 'Wabel assistant' })
  await chat.getByRole('textbox').fill('Draft a transfer of 4 blankets from Atlas depot to Amel depot')
  await chat.getByRole('button', { name: 'Send', exact: true }).click()
  await chat.getByRole('button', { name: 'Review in form' }).click()
  const form = page.locator('#proposal')
  await expect(form.getByLabel('Source warehouse').locator('option:checked')).toHaveText('Atlas depot')
  await expect(form.getByLabel('Receiving warehouse').locator('option:checked')).toHaveText('Amel depot')
  await expect(form.getByLabel('Quantity')).toHaveValue('4')
  await expect(form.locator('[name=product] option:checked')).toHaveText('Blanket (piece)')
  await form.getByRole('button', { name: 'Request transfer' }).click()
  const detail = page.locator('.adm-panel-head').filter({has: page.getByRole('heading', { name: 'Blanket', exact: true })})
  await expect(detail).toContainText('Atlas depot → Amel depot')
  await expect(detail.getByText('Awaiting destination approval')).toBeVisible()
})

test('coordinator assessment draft opens the dashboard with editable observations', async ({ page }) => {
  await login(page, 'coord.atlas')
  await page.getByRole('link', { name: 'Wabel assistant', exact: true }).click()
  const chat = page.getByRole('region', { name: 'Wabel assistant' })
  await chat.getByRole('textbox').fill('Draft an assessment. Already received 2 blankets, still need 3 blankets.')
  await chat.getByRole('button', { name: 'Send', exact: true }).click()
  await chat.getByRole('button', { name: 'Review in form' }).click()
  const assessment = page.locator('details#assessment')
  await expect(assessment).toHaveAttribute('open', '')
  await expect(assessment.getByLabel('Field observations')).toHaveValue(/still need 3 blankets/)
  await expect(assessment.locator('[name=product] option:checked')).toHaveText('Blanket · piece')
  await expect(assessment.getByLabel('Quantity', {exact: true})).toHaveValue('3')
  await assessment.locator('select[name=area]').selectOption({label:'Hall Quarter'})
  await assessment.getByRole('button', { name: 'Submit assessment' }).click()
  await expect(assessment.getByRole('status')).toContainText('Saved')
})
