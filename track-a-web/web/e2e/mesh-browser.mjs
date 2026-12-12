// Invoked by the Kotlin/PostgreSQL test with a short-lived local TLS leaf.
import { chromium, expect } from '@playwright/test'
import { mkdirSync } from 'node:fs'
import { join } from 'node:path'

const [origin, pin, reference] = process.argv.slice(2)
const browser = await chromium.launch({executablePath: process.env.CHROMIUM_PATH,
  args: ['--ignore-certificate-errors-spki-list=' + pin]})
try {
  const page = await browser.newPage({viewport:{width:1280,height:850}})
  page.setDefaultTimeout(10000)
  const errors = []
  page.on('pageerror', e => errors.push(e.message))
  const evidence = process.env.RELIEF_EVIDENCE
  async function capture(name) {
    if (evidence) {
      mkdirSync(evidence, {recursive:true})
      await page.screenshot({path:join(evidence,name+'.png')})
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true)
  }
  await page.goto(origin + '/#/login')
  await page.evaluate(() => localStorage.setItem('lang','en'))
  await page.reload()
  await page.getByLabel('Login', {exact:true}).fill('coord')
  await page.getByLabel('Password', {exact:true}).fill(process.env.BROWSER_TEST_PASSWORD)
  await page.getByRole('button',{name:'Sign in',exact:true}).press('Enter')
  await page.getByRole('button',{name:'Sign out'}).waitFor()
  await page.goto(origin+'/#/inbox')
  await page.getByRole('link',{name:new RegExp(reference)}).waitFor()
  await capture('web-inbox-en')
  await page.getByRole('link',{name:new RegExp(reference)}).click()
  await page.waitForURL('**/#/incidents/**')
  await page.getByRole('heading',{name:reference,exact:true}).waitFor()
  await page.locator('section.detail').getByText('Synthetic exercise',{exact:true}).first().waitFor()
  await capture('web-case-en')
  await page.goto(origin+'/#/coverage')
  await page.getByText('Resources now',{exact:true}).waitFor()
  await capture('web-coverage-en')
  await page.goto(origin+'/#/teams')
  await page.getByLabel('New team name').fill('Training logistics')
  await page.getByRole('button',{name:'Create team'}).click()
  await expect(page.getByRole('option',{name:'Training logistics'})).toHaveCount(1)
  await capture('web-teams-en')
  await page.goto(origin+'/#/families')
  await page.getByLabel('Household size').fill('4')
  await page.getByRole('button',{name:'Save',exact:true}).click()
  await page.getByRole('button',{name:'Confirm household verification'}).click()
  await expect(page.getByRole('button',{name:'Confirm household verification'})).toHaveCount(0)
  await page.goto(origin+'/#/warehouse')
  await page.getByRole('heading',{name:'Movement history'}).waitFor()
  await capture('web-warehouse-en')
  await page.evaluate(() => localStorage.setItem('lang','ar'))
  await page.setViewportSize({width:390,height:844})
  await page.goto(origin+'/#/inbox')
  await page.reload()
  await expect(page.locator('html')).toHaveAttribute('dir','rtl')
  await page.getByRole('link',{name:new RegExp(reference)}).waitFor()
  await capture('web-inbox-ar')
  await page.getByRole('link',{name:new RegExp(reference)}).focus()
  await page.keyboard.press('Enter')
  await page.getByRole('heading',{name:reference,exact:true}).waitFor()
  await page.locator('section.detail').getByText('Training tent',{exact:false}).first().waitFor()
  expect(errors).toEqual([])
} finally {
  await browser.close()
}
