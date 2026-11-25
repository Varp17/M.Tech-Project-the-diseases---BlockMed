// Run only against a disposable, configured QA server after smoke.cjs.
const assert = require('node:assert/strict')
const fs = require('node:fs/promises')
const path = require('node:path')
const { randomBytes } = require('node:crypto')
const { chromium } = require(process.argv[2] || 'playwright')
const baseURL = process.argv[3]
const imagePath = process.argv[4]
const username = process.env.BLOCKMED_E2E_USERNAME
const password = process.env.BLOCKMED_E2E_PASSWORD
if (!baseURL || !imagePath || !username || !password) throw new Error('Supply QA URL, image path and existing disposable E2E account environment variables')

;(async () => {
  const browser = await chromium.launch({ channel: 'chrome', headless: true })
  const page = await browser.newPage({ viewport: { width: 1440, height: 1080 } })
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  const output = path.resolve('artifacts/browser-qa')
  await fs.mkdir(output, { recursive: true })
  try {
    await page.goto(baseURL, { waitUntil: 'networkidle' })
    await page.getByRole('textbox', { name: 'Username', exact: true }).fill(username)
    await page.getByLabel('Password', { exact: true }).fill(password)
    await page.getByRole('button', { name: 'Sign in', exact: true }).click()
    await page.getByText('RESEARCH SERVER CONNECTED', { exact: true }).waitFor()
    await page.getByRole('button', { name: 'Model exploration', exact: true }).click()
    await page.getByRole('button', { name: 'Image inspection', exact: true }).click()
    await page.getByRole('combobox', { name: 'Image modality', exact: true }).selectOption('pulmonary')
    await page.getByRole('combobox', { name: 'Image disease group', exact: true }).selectOption('pneumonia')
    await page.locator('#patient-photo-input').setInputFiles(imagePath)
    await page.getByRole('button', { name: 'Inspect image and model availability', exact: true }).click()
    await page.getByRole('heading', { name: /RESEARCH IMAGE CLASS [01]/ }).waitFor()
    assert.match(await page.locator('.prediction-card').innerText(), /not a diagnosis|cannot support clinical/i)
    await page.getByText('Model-derived Grad-CAM on the processed image', { exact: true }).click()
    const explanation = page.getByRole('img', { name: /Grad-CAM attribution for research reference class/ })
    await explanation.waitFor()
    assert.ok((await explanation.getAttribute('src')).startsWith('data:image/png;base64,'))
    await page.screenshot({ path: path.join(output, 'desktop-research-image-model.png'), fullPage: true })
    await page.getByRole('button', { name: 'Integrations', exact: true }).click()
    await page.getByRole('button', { name: 'Check configured integrations', exact: true }).click()
    await page.getByText('Connected · FHIR 4.0.1', { exact: true }).waitFor()
    await page.getByText(/Verified local EVM · chain 31337/).waitFor()
    await page.getByRole('textbox', { name: 'FHIR DiagnosticReport ID', exact: true }).fill('software-fixture')
    await page.getByRole('button', { name: 'Read selected report', exact: true }).click()
    await page.getByText('Selected report resource', { exact: true }).waitFor()
    await page.getByRole('textbox', { name: 'Research subject pseudonym', exact: true }).fill('qa-public-image')
    const ready = page.waitForEvent('download')
    await page.getByRole('button', { name: 'Download research FHIR bundle', exact: true }).click()
    const file = await ready
    const filePath = path.join(output, 'research-fhir-bundle.json')
    await file.saveAs(filePath)
    const bundle = JSON.parse(await fs.readFile(filePath, 'utf8'))
    assert.equal(bundle.type, 'collection')
    assert.equal(bundle.entry[0].resource.meta.tag[0].code, 'research-only')
    assert.equal(bundle.entry[1].resource.status, 'preliminary')
    assert.equal(bundle.entry[1].resource.result[0].reference, bundle.entry[0].fullUrl)
    await page.screenshot({ path: path.join(output, 'desktop-integrations.png'), fullPage: true })
    await page.setViewportSize({ width: 390, height: 844 })
    const widths = await page.evaluate(() => ({ document: document.documentElement.scrollWidth, viewport: innerWidth }))
    assert.ok(widths.document <= widths.viewport + 1)
    await page.screenshot({ path: path.join(output, 'mobile-integrations.png'), fullPage: true })

    const other = await browser.newContext()
    const origin = new URL(baseURL).origin
    const previousLogin = await other.request.post(baseURL + '/api/auth/login', { data: { username, password }, headers: { Origin: origin } })
    assert.equal(previousLogin.status(), 200)
    const nextPassword = randomBytes(24).toString('base64url')
    await page.getByRole('button', { name: 'Account security', exact: true }).click()
    await page.getByLabel('Current password', { exact: true }).fill(password)
    await page.getByLabel('New password', { exact: true }).fill(nextPassword)
    await page.getByLabel('Confirm new password', { exact: true }).fill(nextPassword)
    await page.getByRole('button', { name: 'Change password', exact: true }).click()
    await page.getByText('Password changed. All previous sessions were revoked; this browser has a new session.', { exact: true }).waitFor()
    assert.equal((await other.request.get(baseURL + '/api/status')).status(), 401)
    assert.equal((await page.request.get(baseURL + '/api/status')).status(), 200)
    await other.close()
    assert.deepEqual(errors, [])
    console.log(JSON.stringify({ passed: true, checks: ['real public research model scoring', 'gradient-derived explanation',
      'verified local blockchain status', 'read-only FHIR fixture status/report', 'offline FHIR export', 'mobile integration layout',
      'password rotation and old-session revocation', 'no page errors'] }, null, 2))
  } catch (error) {
    await page.screenshot({ path: path.join(output, 'integrations-failure.png'), fullPage: true }).catch(() => {})
    throw error
  } finally { await browser.close() }
})().catch(error => { console.error(error); process.exitCode = 1 })
