// Run against a disposable server/database. This creates QA annotation records.
// node frontend/e2e/smoke.cjs <playwright-package-path> http://127.0.0.1:8765
const assert = require('node:assert/strict')
const fs = require('node:fs/promises')
const path = require('node:path')
const { createHash, randomBytes } = require('node:crypto')
const { chromium } = require(process.argv[2] || 'playwright')
const baseURL = process.argv[3]
if (!baseURL) throw new Error('Supply the URL of a disposable BlockMed test server')

;(async () => {
  const browser = await chromium.launch({ channel: 'chrome', headless: true })
  const page = await browser.newPage({ viewport: { width: 1440, height: 1080 } })
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  const qaID = `qa-browser-${Date.now()}`
  const qaUsername = process.env.BLOCKMED_E2E_USERNAME || `qa-${Date.now()}`
  const qaPassword = process.env.BLOCKMED_E2E_PASSWORD || randomBytes(24).toString('base64url')
  const qaViewer = `${qaID}-viewer`
  const qaViewerPassword = randomBytes(24).toString('base64url')
  const origin = new URL(baseURL).origin
  await page.route('**/api/samples', async route => {
    const response = await route.fetch()
    const data = await response.json()
    data.samples.unshift({ ...data.samples[0], id: qaID, label: 'QA synthetic sample (browser check)' })
    await route.fulfill({ response, json: data })
  })
  const output = path.resolve('artifacts/browser-qa')
  await fs.mkdir(output, { recursive: true })
  try {
    const initialSession = await (await page.request.get(`${baseURL}/api/auth/session`)).json()
    await page.goto(baseURL, { waitUntil: 'networkidle' })
    const signIn = async (username, password) => {
      await page.getByRole('heading', { name: 'Sign in to BlockMed', exact: true }).waitFor()
      await page.getByRole('textbox', { name: 'Username', exact: true }).fill(username)
      await page.getByLabel('Password', { exact: true }).fill(password)
      await page.getByRole('button', { name: 'Sign in', exact: true }).click()
      await page.getByText('RESEARCH SERVER CONNECTED', { exact: true }).waitFor()
    }
    if (initialSession.auth_enabled) {
      if (initialSession.setup_required) {
        await page.getByRole('heading', { name: 'Create the local administrator', exact: true }).waitFor()
        await page.screenshot({ path: path.join(output, 'desktop-first-run.png'), fullPage: true })
        await page.getByRole('textbox', { name: 'Username', exact: true }).fill(qaUsername)
        await page.getByLabel('Password', { exact: true }).fill(qaPassword)
        await page.getByLabel('Confirm password', { exact: true }).fill(qaPassword)
        await page.getByRole('button', { name: 'Create administrator', exact: true }).click()
      } else {
        if (!process.env.BLOCKMED_E2E_USERNAME || !process.env.BLOCKMED_E2E_PASSWORD) throw new Error('Use a fresh disposable auth database or provide BLOCKMED_E2E_USERNAME/PASSWORD for the QA account')
        await signIn(qaUsername, qaPassword)
      }
    }
    await page.getByText('RESEARCH SERVER CONNECTED', { exact: true }).waitFor()
    assert.equal(await page.getByRole('combobox', { name: 'Select Byzantine attack vector' }).locator('option').count(), 2)
    await page.screenshot({ path: path.join(output, 'desktop-overview.png'), fullPage: true })

    await page.getByRole('button', { name: 'Model exploration', exact: true }).click()
    await page.getByRole('button', { name: 'Evaluate synthetic sample', exact: true }).click()
    await page.getByRole('heading', { name: /SYNTHETIC CLASS [01]/ }).waitFor()
    assert.match(await page.locator('.prediction-card').innerText(), /not a probability of disease/)

    await page.getByRole('button', { name: 'Annotation review', exact: true }).click()
    await page.getByRole('combobox', { name: 'Reference label', exact: true }).selectOption('1')
    await page.getByRole('combobox', { name: 'Review status', exact: true }).selectOption('reviewed')
    await page.getByRole('button', { name: 'Save annotation', exact: true }).click()
    await page.getByText('Annotation saved to the local database.', { exact: true }).waitFor()
    const row = page.getByRole('row').filter({ hasText: qaID })
    await row.waitFor()
    await row.getByRole('button', { name: 'Edit', exact: true }).click()
    await page.getByRole('textbox', { name: 'Review notes (no identifying information)', exact: true }).fill('QA revision: metadata survives refresh')
    await page.getByRole('button', { name: 'Save revision', exact: true }).click()
    await page.getByText('Annotation saved to the local database.', { exact: true }).waitFor()
    await row.getByRole('button', { name: 'Edit', exact: true }).click()
    await page.getByRole('heading', { name: /Edit annotation #/ }).waitFor()
    assert.equal(await page.getByRole('textbox', { name: 'Review notes (no identifying information)', exact: true }).inputValue(), 'QA revision: metadata survives refresh')
    await page.getByRole('combobox', { name: 'Dataset split', exact: true }).selectOption('test')
    await page.getByRole('button', { name: 'Save revision', exact: true }).click()
    await page.getByText('Reviewed patient/image assignments are retained across revisions and deletion', { exact: true }).waitFor()
    await page.getByRole('button', { name: 'Cancel edit', exact: true }).click()
    const downloadReady = page.waitForEvent('download')
    await page.getByRole('button', { name: 'Export reviewed', exact: true }).click()
    const download = await downloadReady
    const downloadPath = path.join(output, 'reviewed-manifest.json')
    await download.saveAs(downloadPath)
    const manifest = JSON.parse(await fs.readFile(downloadPath, 'utf8'))
    const saved = manifest.items.find(item => item.sample_id === qaID)
    assert.equal(saved.reference_label, 1)
    assert.equal(saved.revision, 2)
    assert.equal(saved.split, 'train')
    if (initialSession.auth_enabled) {
      assert.equal(saved.reviewed_by.username, qaUsername)
      assert.equal(saved.reviewer_authenticated, true)
    }
    await page.reload({ waitUntil: 'networkidle' })
    await page.getByRole('button', { name: 'Annotation review', exact: true }).click()
    await page.getByRole('row').filter({ hasText: qaID }).waitFor()
    await page.screenshot({ path: path.join(output, 'desktop-annotations.png'), fullPage: true })

    await page.getByRole('button', { name: 'Model exploration', exact: true }).click()
    await page.getByRole('button', { name: 'Image inspection', exact: true }).click()
    assert.equal(await page.locator('.prediction-card').count(), 0)
    const png = await page.screenshot()
    await page.locator('#patient-photo-input').setInputFiles({ name: 'qa-screen.png', mimeType: 'image/png', buffer: png })
    await page.getByRole('combobox', { name: 'Image modality', exact: true }).selectOption('pulmonary')
    await page.getByRole('button', { name: 'Inspect image and model availability', exact: true }).click()
    await page.getByRole('heading', { name: 'ANALYSIS UNAVAILABLE', exact: true }).waitFor()
    assert.equal(await page.locator('.prob-bar-container').count(), 0)
    assert.doesNotMatch(await page.locator('.prediction-card').innerText(), /Synthetic class 1 score/)

    await page.getByRole('button', { name: 'Annotation review', exact: true }).click()
    await page.getByRole('combobox', { name: 'Disease group', exact: true }).selectOption('pneumonia')
    await page.getByRole('textbox', { name: 'Patient pseudonym', exact: true }).fill(`${qaID}-image`)
    await page.getByRole('textbox', { name: 'Hospital / site pseudonym', exact: true }).fill('qa-site')
    await page.getByRole('button', { name: 'Save annotation', exact: true }).click()
    await page.getByText('Annotation saved to the local database.', { exact: true }).waitFor()
    const records = await (await page.request.get(`${baseURL}/api/annotations?limit=500`)).json()
    const imageRecord = records.items.find(item => item.patient_id === `${qaID}-image`)
    assert.equal(imageRecord.image_sha256, createHash('sha256').update(png).digest('hex'))
    assert.equal(imageRecord.review_status, 'draft')
    assert.equal(imageRecord.reference_label, null)
    await page.getByRole('button', { name: 'Model exploration', exact: true }).click()

    await page.getByRole('button', { name: 'Architecture', exact: true }).first().click()
    await page.getByRole('dialog').waitFor()
    await page.keyboard.press('Escape')
    assert.equal(await page.getByRole('dialog').count(), 0)
    await page.setViewportSize({ width: 390, height: 844 })
    await page.screenshot({ path: path.join(output, 'mobile-image-abstention.png'), fullPage: true })
    const widths = await page.evaluate(() => ({ page: document.documentElement.scrollWidth, viewport: innerWidth }))
    assert.ok(widths.page <= widths.viewport + 1, `Mobile overflow: ${JSON.stringify(widths)}`)
    const authChecks = []
    if (initialSession.auth_enabled) {
      await page.setViewportSize({ width: 1440, height: 1080 })
      await page.getByRole('button', { name: 'Manage accounts', exact: true }).click()
      await page.getByRole('textbox', { name: 'New username', exact: true }).fill(qaViewer)
      await page.getByLabel('Initial password', { exact: true }).fill(qaViewerPassword)
      await page.getByRole('combobox', { name: 'Account role', exact: true }).selectOption('viewer')
      await page.getByRole('button', { name: 'Create account', exact: true }).click()
      await page.getByText(`Account ${qaViewer} created with the viewer role.`, { exact: true }).waitFor()
      await page.getByRole('button', { name: 'Sign out', exact: true }).click()
      await page.getByRole('heading', { name: 'Sign in to BlockMed', exact: true }).waitFor()
      assert.equal(await page.locator('.prediction-card').count(), 0)
      assert.equal((await page.request.get(`${baseURL}/api/annotations`)).status(), 401)
      await signIn(qaViewer, qaViewerPassword)
      assert.equal(await page.getByRole('button', { name: 'Manage accounts', exact: true }).count(), 0)
      assert.equal(await page.getByRole('button', { name: 'Export research audit', exact: true }).count(), 0)
      assert.equal(await page.getByRole('button', { name: 'Reset research simulation', exact: true }).count(), 0)
      assert.equal(await page.getByRole('button', { name: 'Step 1 honest round', exact: true }).isDisabled(), true)
      const viewerSession = await (await page.request.get(`${baseURL}/api/auth/session`)).json()
      const denied = await page.request.post(`${baseURL}/api/simulate-step`, { data: { inject_attack: false }, headers: { Origin: origin, 'X-CSRF-Token': viewerSession.csrf_token } })
      assert.equal(denied.status(), 403)
      await page.getByRole('button', { name: 'Annotation review', exact: true }).click()
      await page.getByRole('row').filter({ hasText: qaID }).first().waitFor()
      assert.equal(await page.getByRole('button', { name: 'Save annotation', exact: true }).count(), 0)
      assert.equal(await page.getByRole('button', { name: 'Edit', exact: true }).count(), 0)
      await page.screenshot({ path: path.join(output, 'desktop-viewer-readonly.png'), fullPage: true })
      await page.getByRole('button', { name: 'Sign out', exact: true }).click()
      await signIn(qaUsername, qaPassword)
      await page.getByRole('button', { name: 'Annotation review', exact: true }).click()
      await page.getByRole('row').filter({ hasText: qaID }).first().waitFor()
      const adminSession = await (await page.request.get(`${baseURL}/api/auth/session`)).json()
      assert.equal((await page.request.post(`${baseURL}/api/auth/logout`, { headers: { Origin: origin, 'X-CSRF-Token': adminSession.csrf_token } })).status(), 200)
      await page.getByRole('button', { name: 'Refresh', exact: true }).click()
      await page.getByRole('heading', { name: 'Sign in to BlockMed', exact: true }).waitFor()
      assert.equal(await page.getByRole('table').count(), 0)
      assert.match(await page.locator('body').innerText(), /Your session ended/)
      authChecks.push('first-admin setup/login', 'authenticated review identity', 'account creation', 'logout clears workspace', 'viewer read-only/403 enforcement', 'login retains saved metadata', '401 clears expired session')
    }
    assert.deepEqual(errors, [])
    console.log(JSON.stringify({ passed: true, checks: ['desktop load', 'synthetic scoring', 'annotation save/revise/refresh/export',
      'historical split guard', 'image abstention', 'image fingerprint annotation', 'modal Escape', 'mobile layout', 'no browser errors', ...authChecks], annotation_id: saved.id,
      screenshots: output }, null, 2))
  } catch (error) {
    await page.screenshot({ path: path.join(output, 'failure.png'), fullPage: true }).catch(() => {})
    console.error(JSON.stringify({ errors, text: (await page.locator('body').innerText()).slice(-15000) }, null, 2))
    throw error
  } finally {
    await browser.close()
  }
})().catch(error => { console.error(error); process.exitCode = 1 })
