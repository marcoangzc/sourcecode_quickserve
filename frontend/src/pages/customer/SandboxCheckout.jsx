// Board: customer → payment · Card sandbox – the payment gateway's own test page (built-in sandbox
// until the team picks a real gateway; see backend/app/services/payment_gateway.py).
// The card number never leaves this page: only "success" or "declined" is sent (NFR-11).
import { useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { api } from '../../api/client'
import { Alert, Badge, Btn, Field, rm } from '../../components/lib'
import { useLoad } from '../../components/usePolling'
import { CustomerPage, RESTAURANT } from '../../layout/frames'
import { Opt } from './Cart'

const DECLINE = '4000000000000002'

// Basic card checks like a real gateway page (issue #17): any Luhn-valid 12–19 digit number works in test mode
function luhn(d) {
  let sum = 0
  for (let i = 0; i < d.length; i++) {
    let n = Number(d[d.length - 1 - i])
    if (i % 2) { n *= 2; if (n > 9) n -= 9 }
    sum += n
  }
  return sum % 10 === 0
}
export function cardErrors(card, exp, cvc, now = new Date()) {
  const e = {}
  const d = card.replace(/[\s-]/g, '')
  if (!d) e.card = 'Enter the card number.'
  else if (!/^\d{12,19}$/.test(d) || !luhn(d)) e.card = 'This card number is not valid.'
  const m = exp.trim().match(/^(\d{1,2})\s*\/\s*(\d{2})$/)
  if (!exp.trim()) e.exp = 'Enter the expiry date.'
  else if (!m || Number(m[1]) < 1 || Number(m[1]) > 12) e.exp = 'Use MM / YY, for example 08 / 29.'
  else {
    const endOfMonth = new Date(2000 + Number(m[2]), Number(m[1]), 1)     // first day of the next month
    if (endOfMonth <= now) e.exp = 'This card has expired.'
  }
  if (!cvc.trim()) e.cvc = 'Enter the CVC.'
  else if (!/^\d{3,4}$/.test(cvc.trim())) e.cvc = 'The CVC is the 3 or 4 digits on the back of the card.'
  return e
}

export default function SandboxCheckout() {
  const { session } = useParams()
  const nav = useNavigate()
  const { data, error } = useLoad(() => api(`/api/sandbox/checkout/${session}`, { auth: false }), [session])
  const [card, setCard] = useState('4242 4242 4242 4242')
  const [exp, setExp] = useState('12 / 28')
  const [cvc, setCvc] = useState('123')
  const [name, setName] = useState('')
  // Like a real gateway page, the customer picks how to pay here; the backend records it (API.md §10)
  const [channel, setChannel] = useState('Card')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  const [errs, setErrs] = useState({})            // card field errors, shown after Pay is pressed
  // outcome: success | declined (test decline card) | cancel. Card details are checked only when paying by card.
  const pay = async (outcome) => {
    if (outcome !== 'cancel' && channel === 'Card') {
      const e = cardErrors(card, exp, cvc)
      setErrs(e)
      if (Object.keys(e).length) return
    }
    setBusy(true); setErr(null)
    try {
      // the gateway only reports "not paid" for a decline or a cancel; the bill page words it neutrally
      const r = await api(`/api/sandbox/checkout/${session}/pay`, { method: 'POST', body: { outcome: outcome === 'success' ? 'success' : 'declined', channel }, auth: false })
      nav(r.redirect, { replace: true })
    } catch (e) { setErr(e.message); setBusy(false) }
  }
  const declined = channel === 'Card' && card.replace(/\D/g, '') === DECLINE
  const head = <header className="qs-chd qs-gw"><div className="flex-grow-1"><div className="qs-chd-t">PayGate</div>
    <div className="qs-chd-s">Paying {RESTAURANT}</div></div><Badge tone="outline">Test mode</Badge></header>
  if (error) return <CustomerPage head={head}><Alert tone="danger" title={error.message} /></CustomerPage>
  return (
    <CustomerPage head={head} bar={<><Btn lg block dis={busy || !data} onClick={() => pay(declined ? 'declined' : 'success')}>Pay {data ? rm(data.amount) : ''}</Btn>
      <Btn kind="link" block dis={busy} onClick={() => pay('cancel')}>Cancel and go back</Btn></>}>
      {data && <div><div className="small text-secondary">Amount</div><div className="qs-mid">{rm(data.amount)}</div>
        <div className="small text-secondary">Table {data.label} · Order #{data.orders.join(', #')}</div></div>}
      {err && <Alert tone="danger" title={err} />}
      <fieldset className="d-flex flex-column gap-2"><legend className="fs-6 fw-semibold mb-0">Pay with</legend>
        <Opt on={channel === 'Card'} title="Card" desc="Visa or Mastercard" icon="credit-card" name="ch" onPick={() => setChannel('Card')} />
        <Opt on={channel === 'OnlineBanking'} title="Online banking" desc="FPX" icon="bank" name="ch" onPick={() => setChannel('OnlineBanking')} />
        <Opt on={channel === 'EWallet'} title="E-wallet" desc="Touch 'n Go, GrabPay, Boost" icon="wallet2" name="ch" onPick={() => setChannel('EWallet')} />
      </fieldset>
      {channel === 'Card' && <>
        <Field label="Card number" value={card} onChange={(v) => { setCard(v); setErrs((e) => ({ ...e, card: undefined })) }} inputMode="numeric" autoComplete="cc-number"
          err={errs.card} help={errs.card ? '' : 'Test cards: 4242 4242 4242 4242 pays, 4000 0000 0000 0002 is declined.'} />
        <div className="d-flex gap-3 align-items-start">
          <Field label="Expiry" value={exp} onChange={(v) => { setExp(v); setErrs((e) => ({ ...e, exp: undefined })) }} ph="MM / YY" autoComplete="cc-exp" err={errs.exp} c="flex-grow-1" />
          <Field label="CVC" value={cvc} onChange={(v) => { setCvc(v); setErrs((e) => ({ ...e, cvc: undefined })) }} inputMode="numeric" autoComplete="cc-csc" err={errs.cvc} c="flex-grow-1" /></div>
        <Field label="Name on card" value={name} onChange={setName} /></>}
    </CustomerPage>
  )
}
