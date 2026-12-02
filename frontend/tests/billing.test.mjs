import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'

const source = (await readFile(new URL('../src/api/client.js', import.meta.url), 'utf8')).replace(/import\.meta\.env\.VITE_API_(URL|BASE_URL)/, '"http://verigate.test"')
const { billingApi, sessionStore, ApiError } = await import(`data:text/javascript;base64,${Buffer.from(source).toString('base64')}`)
const storage = new Map()
globalThis.sessionStorage = { getItem: (key) => storage.get(key), setItem: (key, value) => storage.set(key, value), removeItem: (key) => storage.delete(key) }

test('billing summary includes auth and returns usage', async () => {
  sessionStore.set('billing-token')
  globalThis.fetch = async (url, options) => {
    assert.equal(url, 'http://verigate.test/api/v1/billing/summary')
    assert.equal(options.headers.get('Authorization'), 'Bearer billing-token')
    return { ok: true, json: async () => ({ plan: 'free', used: 3, limit: 10 }) }
  }
  assert.deepEqual(await billingApi.summary(), { plan: 'free', used: 3, limit: 10 })
})

test('billing sync verifies provider state server-side', async () => {
  sessionStore.set('billing-token')
  globalThis.fetch = async (url, options) => {
    assert.equal(url, 'http://verigate.test/api/v1/billing/sync')
    assert.equal(options.method, 'POST')
    assert.equal(options.headers.get('Authorization'), 'Bearer billing-token')
    return { ok: true, json: async () => ({ plan: 'pro', status: 'active', used: 0, limit: 200 }) }
  }
  assert.equal((await billingApi.sync()).plan, 'pro')
})

test('billing UI does not claim mandate authorization is a payment', async () => {
  const page = await readFile(new URL('../src/pages/BillingPage.jsx', import.meta.url), 'utf8')
  assert.doesNotMatch(page, /Payment received/)
  assert.match(page, /Mandate authorized/)
  assert.match(page, /temporary ₹5 mandate-verification charge/)
  assert.match(page, /Checkout and payments are simulated; no real money moves/)
})

test('structured quota errors retain upgrade fields', async () => {
  globalThis.fetch = async () => ({
    ok: false, status: 429,
    json: async () => ({ detail: { code: 'quota_exceeded', message: 'Monthly AI analysis quota exceeded', plan: 'free', used: 10, limit: 10 } }),
  })
  await assert.rejects(
    billingApi.summary(),
    (error) => error instanceof ApiError && error.code === 'quota_exceeded' && error.plan === 'free' && error.used === 10,
  )
})
