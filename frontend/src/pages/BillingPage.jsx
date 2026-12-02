import { Check, CreditCard, LoaderCircle, RefreshCw, Sparkles } from 'lucide-react'
import { useEffect, useState } from 'react'
import { billingApi } from '../api/client'
import { useAuth } from '../auth/useAuth'

function loadRazorpayCheckout() {
  if (window.Razorpay) return Promise.resolve()
  return new Promise((resolve, reject) => {
    const script = document.createElement('script')
    script.src = 'https://checkout.razorpay.com/v1/checkout.js'
    script.onload = resolve
    script.onerror = () => reject(new Error('Unable to load Razorpay Checkout.'))
    document.head.appendChild(script)
  })
}

export function BillingPage() {
  const { user } = useAuth()
  const [summary, setSummary] = useState(null)
  const [loading, setLoading] = useState(true)
  const [working, setWorking] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  async function refresh() {
    setLoading(true); setError('')
    try { setSummary(await billingApi.summary()) }
    catch (err) { setError(err.message) }
    finally { setLoading(false) }
  }

  useEffect(() => { refresh() }, [])

  async function upgrade() {
    setWorking(true); setError(''); setNotice('')
    try {
      const checkout = await billingApi.subscribe()
      await loadRazorpayCheckout()
      const razorpay = new window.Razorpay({
        key: checkout.key_id, subscription_id: checkout.subscription_id,
        name: 'VeriGate', description: 'VeriGate Pro subscription',
        prefill: { name: user?.full_name || '', email: user?.email || '' },
        handler: () => setNotice('Payment received. Your plan will update after Razorpay confirms the webhook.'),
        modal: { ondismiss: () => setWorking(false) }, theme: { color: '#8b5cf6' },
      })
      razorpay.on('payment.failed', (event) => setError(event?.error?.description || 'Payment failed.'))
      razorpay.open()
    } catch (err) { setError(err.message || 'Unable to start checkout.') }
    finally { setWorking(false) }
  }

  async function cancel() {
    setWorking(true); setError(''); setNotice('')
    try {
      await billingApi.cancel()
      setNotice('Cancellation scheduled. Pro access remains active through the current billing period.')
      await refresh()
    } catch (err) { setError(err.message || 'Unable to schedule cancellation.') }
    finally { setWorking(false) }
  }

  if (loading) return <main className="command-center"><div className="loading-state"><LoaderCircle className="spinner" /> Loading billing…</div></main>
  const percent = summary ? Math.min((summary.used / Math.max(summary.limit, 1)) * 100, 100) : 0
  return (
    <main className="command-center billing-page" aria-label="Billing and plan settings">
      <section className="command-center-header">
        <div><p className="eyebrow"><CreditCard size={14} /> BILLING</p><h2>Plans &amp; AI usage</h2><p className="command-subtitle">Manage the plan that covers AI Failure Detective usage for projects you own.</p></div>
        <button className="secondary-button" type="button" onClick={refresh}><RefreshCw size={14} /> Refresh</button>
      </section>
      {error && <div className="form-alert" role="alert">{error}</div>}
      {notice && <div className="form-success" role="status">{notice}</div>}
      <section className="billing-usage-card">
        <div><span className="meta-label">CURRENT PLAN</span><h3>{summary?.plan?.toUpperCase()}</h3></div>
        <div className="billing-usage-copy"><strong>{summary?.used} / {summary?.limit}</strong> AI analyses used this month</div>
        <div className="usage-progress" aria-label={`${percent}% of monthly AI quota used`}><span style={{ width: `${percent}%` }} /></div>
        <small>Resets {summary?.resets_at ? new Date(summary.resets_at).toLocaleDateString() : 'next month'}.</small>
      </section>
      <section className="pricing-grid">
        <article className={`pricing-card ${summary?.plan === 'free' ? 'is-current' : ''}`}>
          <h3>Free</h3><p className="pricing-price">₹0</p>
          <ul><li><Check size={14} /> 10 AI analyses/month</li><li><Check size={14} /> Heuristic diagnosis fallback</li><li><Check size={14} /> Core verification workspace</li></ul>
          <button className="secondary-button" type="button" disabled>{summary?.plan === 'free' ? 'Current plan' : 'Included'}</button>
        </article>
        <article className={`pricing-card pricing-card--pro ${summary?.plan === 'pro' ? 'is-current' : ''}`}>
          <div className="pricing-kicker"><Sparkles size={13} /> PRO</div><h3>Pro</h3><p className="pricing-price">Configured in Razorpay</p>
          <ul><li><Check size={14} /> 200 AI analyses/month</li><li><Check size={14} /> Cached analyses do not consume quota</li><li><Check size={14} /> PR and report AI diagnostics</li></ul>
          {summary?.plan === 'pro' ? <button className="secondary-button" type="button" onClick={cancel} disabled={working || summary.cancel_at_period_end}>{summary.cancel_at_period_end ? 'Cancellation scheduled' : 'Cancel at period end'}</button> : <button className="primary-button" type="button" onClick={upgrade} disabled={working}>{working ? <LoaderCircle size={14} className="spinner" /> : <CreditCard size={14} />} Upgrade with Razorpay</button>}
        </article>
      </section>
    </main>
  )
}
