import { test, expect } from '@playwright/test'
import { login, logout, trackOrigins } from './env'

test('accountless SOS, clustered map, synchronized selection and association scope', async ({
  page,
  context,
  baseURL,
}) => {
  const offOrigin = trackOrigins(page, baseURL!)
  await context.grantPermissions(['geolocation'])
  await page.goto('/')
  await page.locator('.public-header .language').click()
  await page.locator('.hero-actions a').first().click()
  const refs: string[] = []
  for (const [index, priority] of ['Critical', 'High', 'Normal'].entries()) {
    await context.setGeolocation({
      latitude: 36.76 + index * 0.00001,
      longitude: index === 2 ? 3.67 : 3.06,
      accuracy: 15,
    })
    await page.getByLabel('Emergency SOS').check()
    await page.getByRole('radio', { name: priority }).check()
    await page.getByLabel('What do you need?').fill('Training SOS ' + index)
    await page.getByRole('button', { name: 'Use my current location' }).click()
    await expect(page.locator('.location')).toContainText('±15')
    await page.getByTestId('send-raw').click()
    const ref = page.locator('.receipt bdi')
    await expect(ref).toBeVisible()
    refs.push(await ref.innerText())
    if (index !== 2) await page.locator('main section button').click()
  }
  await login(page, 'coord')
  const sidebar = page.locator('.sidebar')
  await expect(sidebar).toBeVisible()
  expect((await sidebar.boundingBox())!.x).toBe(0)
  await page.locator('.staff-header .language').click()
  await expect(page.locator('html')).toHaveAttribute('dir', 'rtl')
  expect((await sidebar.boundingBox())!.x).toBeGreaterThan(page.viewportSize()!.width / 2)
  await page.locator('.staff-header .language').click()
  await expect(page.locator('.group-pin')).toContainText('2')
  await page.locator('.case-pin.normal').click()
  await expect(page.locator('.request-list [aria-pressed=true]')).toContainText(refs[2])
  await expect(page.locator('.pin-detail')).toContainText('Training SOS 2')
  await page.locator('.request-list button', { hasText: refs[0] }).click()
  await expect(page.locator('.pin-detail')).toContainText(refs[0])
  await expect(page.locator('.case-pin.critical.picked')).toBeVisible()
  await page.getByRole('combobox', { name: 'Type', exact: true }).selectOption('SOS')
  await page.getByLabel('Priority').selectOption('high')
  await expect(page.locator('.request-list button')).toHaveCount(1)
  await expect(page.locator('.case-pin.high')).toBeVisible()
  await page.getByRole('button', { name: 'Filters', exact: true }).click()
  await page.getByLabel('Submission date').fill('2000-01-01')
  await expect(page.locator('.case-pin')).toHaveCount(0)
  await page.getByRole('button', { name: 'Reset', exact: true }).click()
  await page
    .getByRole('combobox', { name: 'Association', exact: true })
    .selectOption({ label: 'Atlas Association' })
  await expect(page.locator('.request-list')).toBeVisible()
  await expect(page.locator('.request-list')).not.toContainText(refs[0])
  await expect(page.locator('.case-pin')).toHaveCount(0)
  await logout(page)
  await login(page, 'admin')
  await expect(page.locator('.staff-header select')).toHaveCount(0)
  await expect(sidebar).toHaveCSS('background-color', 'rgb(255, 255, 255)')
  await expect(page.locator('.staff-header')).toHaveCSS('background-color', 'rgb(255, 255, 255)')
  await sidebar.getByRole('link', { name: 'My contributions' }).click()
  await expect(page.locator('.con-hero')).toBeVisible()
  await sidebar.getByRole('link', { name: 'Associations', exact: true }).click()
  await expect(page.locator('.administration')).toBeVisible()
  await page.getByRole('row').filter({hasText:'Atlas Association'}).getByRole('button',{name:'Details'}).click()
  await expect(page.getByRole('dialog').getByRole('heading',{name:'Operational permissions'})).toBeVisible()
  await expect(page.locator('.sidebar [href="#/operations"]')).toHaveCount(0)
  expect((await page.request.get('/api/v1/geography')).status()).toBe(403)
  expect(offOrigin).toEqual([])
})
test('an authorized first aider can record arrival and outcome, then switch workspaces', async ({ page }) => {
  await login(page, 'coord')
  const api = page.request
  const base = '/api/v1'
  const me = await (await api.get(base + '/auth/me')).json()
  const headers = { 'X-CSRF-Token': me.csrf_token }
  const volunteers = await (await api.get(base + '/volunteers')).json()
  const nadia = volunteers.find((row: { name: string }) => row.name.startsWith('Nadia'))
  const org = base + '/organizations/' + nadia.org_id
  const roster = await (await api.get(org + '/roster')).json()
  const member = roster.members.find((row: { user_id: string }) => row.user_id === nadia.user_id)
  expect(
    (
      await api.put(org + '/members/' + member.id + '/responsibilities', {
        headers,
        data: {
          warehouse_ids: [],
          field_authorized: true,
          responder_authorized: true,
        },
      })
    ).ok(),
  ).toBeTruthy()
  expect(
    (await api.post(base + '/volunteers/' + nadia.id + '/skills/first_aid/verify', { headers })).ok(),
  ).toBeTruthy()
  const result = await api.post(base + '/intake/requests', {
    data: {
      submission_id: crypto.randomUUID(),
      type: 'SOS',
      severity: 'critical',
      text: 'Exercise',
      location: { area_id: nadia.area.id, lat: 36.7, lon: 3.17 },
    },
  })
  const receipt = await result.json()
  const inbox = await (await api.get(base + '/incidents')).json()
  const row = inbox.items.find((i: { public_ref: string }) => i.public_ref === receipt.receipt_ref)
  const path = base + '/incidents/' + row.id
  expect(
    (
      await api.post(path + '/triage', {
        headers,
        data: { expected_version: row.version, reviewed_severity: 'critical', reason: 'Exercise' },
      })
    ).ok(),
  ).toBeTruthy()
  const triaged = await (await api.get(path)).json()
  expect(
    (
      await api.post(path + '/assign', {
        headers: { ...headers, 'Idempotency-Key': crypto.randomUUID() },
        data: { expected_version: triaged.version, volunteer_id: nadia.id, skill: 'first_aid' },
      })
    ).ok(),
  ).toBeTruthy()
  await logout(page)
  await login(page, 'vol.amel')
  page.on('dialog', (d) => d.accept())
  await expect(page.getByRole('heading', { name: 'Emergency interventions' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Inbox' })).toHaveCount(0)
  await expect(page.locator('article.task')).toContainText('36.7, 3.17')
  await page.getByRole('button', { name: 'Accept', exact: true }).click()
  await page.getByRole('button', { name: 'Start', exact: true }).click()
  await page.getByRole('button', { name: 'Confirm arrival' }).click()
  await expect(page.locator('article.task .vol-milestones')).toContainText('Arrived on site')
  await page.getByLabel('Outcome').fill('Training complete')
  await page.getByRole('button', { name: 'Record outcome' }).click()
  await page.getByRole('tab', { name: /Mission history.*1/ }).click()
  const completed = page.locator('.task.inactive')
  await expect(completed).toContainText('Training complete')
  const section = await completed.getAttribute('id')
  expect(section).toMatch(/^mission-[0-9a-f-]{36}$/)
  await page.goto('/#/emergency?section=' + section)
  await page.reload()
  await expect(page.getByRole('tab', { name: /Mission history/ })).toHaveAttribute('aria-selected', 'true')
  await expect(completed).toContainText('Training complete')
  await page.getByLabel('Workspace', { exact: true }).selectOption('field')
  await expect(page.locator('.missions.field')).toBeVisible()
  await page.getByLabel('Workspace', { exact: true }).selectOption('personal')
  await expect(page.locator('.con-hero')).toContainText('Nadia')
})
