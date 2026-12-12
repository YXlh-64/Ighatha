import { expect, test } from '@playwright/test'
import { login, logout, trackOrigins } from './env'

// Primary flow (README §9) with the model switched off. Preconditions from scripts/e2e.sh:
// a fresh demo stack and the school gateway event ingested twice (gw-A, gw-B).
test.describe.configure({ mode: 'serial' })

test('demo: duplicate gateway event, mixed-language request, manual reservation, partial delivery', async ({ page, baseURL }) => {
  const offOrigin = trackOrigins(page, baseURL!)

  // ---- Public request page: Arabic RTL by default -------------------------------------------
  await page.goto('/')
  await expect(page.locator('html')).toHaveAttribute('dir', 'rtl')
  await expect(page.locator('html')).toHaveAttribute('lang', 'ar')
  await page.locator('.public-header .language').click()
  await expect(page.locator('html')).toHaveAttribute('dir', 'ltr')

  await page.getByRole('link',{name:'Request assistance',exact:true}).first().click()
  page.on('dialog', dialog=>dialog.accept())
  const hallText = "في القاعة نحتاجو un kit d'eau و10 بطانيات"
  await page.getByLabel('What do you need?').fill(hallText)
  await page.getByLabel('Area (optional)').selectOption({ label: 'Hall Quarter' })
  await page.getByRole('button', { name: 'Review suggested needs' }).click()
  await expect(page.getByText('Automatic suggestions are not available right now')).toBeVisible()

  // First submission fails at the network layer; retry reuses the same submission ID.
  let attempts = 0
  const ids: string[] = []
  await page.route('**/api/v1/intake/requests', async (route) => {
    attempts++
    ids.push(JSON.parse(route.request().postData() ?? '{}').submission_id)
    if (attempts === 1) return route.abort('failed')
    return route.continue()
  })
  await page.getByTestId('send-raw').click()
  await expect(page.getByText('Your request was not confirmed')).toBeVisible()
  await page.getByRole('button', { name: 'Retry' }).click()
  await expect(page.getByRole('heading', { name: 'Your request was received' })).toBeVisible()
  expect(ids).toHaveLength(2)
  expect(ids[0]).toBe(ids[1])
  await expect(page.locator('.receipt bdi')).toHaveText(/^CR-[A-Z0-9]{5}-[A-Z0-9]{5}$/)
  await page.unroute('**/api/v1/intake/requests')

  // ---- Coordinator: two incidents (gateway replay collapsed into one) -----------------------
  await login(page, 'coord')
  await page.getByRole('link',{name:'Inbox',exact:true}).click()
  await expect(page.locator('table.inbox tbody tr')).toHaveCount(2)
  await expect(page.getByText('Phone gateway')).toHaveCount(1)

  // School (gateway): confirm the water-kit line and review urgency.
  await page.locator('tr', { hasText: 'Phone gateway' }).getByRole('link').click()
  await page.getByRole('button', { name: 'Edit' }).click()
  await page.locator('tr.edit-row').getByLabel('Catalogue item').selectOption({ label: 'Water kit (kit)' })
  await page.locator('tr.edit-row').getByRole('button', { name: 'Confirm' }).click()
  await expect(page.locator('table.needs')).toContainText('Confirmed')
  const triage = page.locator('form', { has: page.getByRole('heading', { name: 'Review urgency' }) })
  await triage.getByLabel('High').check()
  await triage.getByLabel('Reason').fill('Verified by phone')
  await triage.getByRole('button', { name: 'Confirm review' }).click()
  await expect(page.locator('.page-head')).toContainText('Triaged')

  // Hall (web): add reviewed lines and review urgency at equal priority.
  await page.getByRole('link', { name: 'Back to inbox' }).click()
  await page.locator('tr', { hasText: 'Web form' }).getByRole('link').click()
  await expect(page.locator('.user-text').first()).toHaveText(hallText)
  for (const [item, qty] of [
    ['Water kit (kit)', '1'],
    ['Blanket (piece)', '10'],
  ]) {
    await page.getByRole('button', { name: '+ Add need line' }).click()
    const form = page.locator('form.add-need')
    await form.getByLabel('Catalogue item').selectOption({ label: item })
    await form.getByLabel('Quantity').fill(qty)
    await form.getByRole('button', { name: 'Save' }).click()
    await expect(form).toHaveCount(0)
  }
  await expect(page.locator('table.needs tbody tr')).toHaveCount(2)
  await triage.getByLabel('High').check()
  await triage.getByLabel('Reason').fill('Checked with shelter manager')
  await triage.getByRole('button', { name: 'Confirm review' }).click()
  await expect(page.locator('.page-head')).toContainText('Triaged')

  // Reserve one kit manually at each depot.
  for(const [source,site] of [['Phone gateway','Amel depot'],['Web form','Atlas depot']]) {
    await page.getByRole('link',{name:'Inbox',exact:true}).click()
    await page.locator('tr',{hasText:source}).getByRole('link').click()
    await page.locator('table.needs tr',{hasText:'Water kit'}).getByRole('button',{name:'Reserve stock'}).click()
    const edit=page.locator('tr.edit-row')
    const value=await edit.locator('option',{hasText:site}).getAttribute('value')
    await edit.getByLabel('Lot').selectOption(value!)
    await edit.getByLabel('Quantity').fill('1')
    await edit.getByRole('button',{name:'Reserve stock'}).click()
    await expect(page.locator('.reservations')).toContainText(site)
  }
  await page.getByRole('link', { name: 'Coverage' }).click()
  await expect(page.locator('.stat', { hasText: 'Confirmed deliveries' })).toContainText('0')

  // ---- Assign responders, reserve blankets ----------------------------------------------------
  await page.getByRole('link', { name: 'Inbox' }).click()
  await page.locator('tr', { hasText: 'Phone gateway' }).getByRole('link').click()
  await page.locator('.volunteers li', { hasText: 'Nadia' }).getByRole('button', { name: 'Assign' }).click()
  await expect(page.locator('.page-head')).toContainText('Assigned')
  await page.getByRole('link', { name: 'Back to inbox' }).click()
  await page.locator('tr', { hasText: 'Web form' }).getByRole('link').click()
  await page.locator('.volunteers li', { hasText: 'Yacine' }).getByRole('button', { name: 'Assign' }).click()
  await expect(page.locator('.page-head')).toContainText('Assigned')
  await page.locator('table.needs tr', { hasText: 'Blanket' }).getByRole('button', { name: 'Reserve stock' }).click()
  const reserve = page.locator('tr.edit-row')
  await reserve.getByLabel('Lot').selectOption({ index: 1 })
  await reserve.getByLabel('Quantity').fill('6')
  await reserve.getByRole('button', { name: 'Reserve stock' }).click()
  await expect(page.locator('table.needs tr', { hasText: 'Blanket' })).toContainText('6')
  await logout(page)

  // ---- Responders record deliveries through their own accounts ------------------------------
  await login(page, 'vol.amel')
  await page.getByRole('link',{name:'My tasks',exact:true}).first().click()
  await page.getByRole('button', { name: 'Accept' }).click()
  await page.locator('.deliver-row').getByLabel('Quantity').fill('1')
  await page.getByRole('button', { name: 'Confirm delivered quantity' }).click()
  await expect(page.getByText('Delivery recorded')).toBeVisible()
  await logout(page)

  await login(page, 'vol.atlas')
  await page.getByRole('link',{name:'My tasks',exact:true}).first().click()
  await page.getByRole('button', { name: 'Accept' }).click()
  const kitRow = page.locator('li', { hasText: 'Water kit' }).locator('.deliver-row')
  await kitRow.getByLabel('Quantity').fill('1')
  await kitRow.getByRole('button', { name: 'Confirm delivered quantity' }).click()
  await expect(page.getByText('Delivery recorded')).toBeVisible()
  const blanketRow = page.locator('li', { hasText: 'Blanket' }).locator('.deliver-row')
  await blanketRow.getByLabel('Quantity').fill('6')
  await blanketRow.getByRole('button', { name: 'Confirm delivered quantity' }).click()
  await expect(page.locator('li', { hasText: 'Blanket' })).toContainText('Still needed 4')
  await logout(page)

  // ---- Everyone with access sees the remaining shortfall ------------------------------------
  await login(page, 'coord')
  await page.getByRole('link', { name: 'Coverage' }).click()
  await expect(page.getByTestId('delivered')).toContainText('Water kit: 2')
  const blanketOutstanding = page.getByTestId('outstanding').locator('tr', { hasText: 'Blanket' })
  await expect(blanketOutstanding).toContainText('Hall Quarter')
  await expect(blanketOutstanding.locator('td').nth(2)).toHaveText('4')
  await page.getByRole('link', { name: 'Inbox' }).click()
  await expect(page.locator('tr', { hasText: 'Web form' })).toContainText('In progress')
  // Refresh keeps the same view (persistent data).
  await page.reload()
  await expect(page.locator('table.inbox tbody tr')).toHaveCount(2)

  expect(offOrigin, `requests left the app origin: ${offOrigin.join(', ')}`).toEqual([])
})

test('a coordinator without access to the intake cell sees an empty inbox', async ({ page, baseURL }) => {
  const offOrigin = trackOrigins(page, baseURL!)
  await page.goto('/')
  await login(page, 'coord.atlas')
  await page.getByRole('link',{name:'Inbox',exact:true}).click()
  await expect(page.getByText('No requests match these filters.')).toBeVisible()
  expect(offOrigin).toEqual([])
})
