// Board: customer → cart-status · Cart · Review order. FR-OR-01.
// Quantity 1–20 per dish; notes folded behind a link; payment method chosen before sending.
import { useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { pub } from '../../api/client'
import { Alert, Btn, I, Kv, Step, Tile, rm } from '../../components/lib'
import { bill } from '../../components/billcalc'
import { useLoad, usePolling } from '../../components/usePolling'
import { CustomerHeader, CustomerPage } from '../../layout/frames'
import { ExpiredQr, useCart } from './CustomerMenu'
import { saveTicket } from '../../components/paidTicket'

export function Opt({ on, title, desc, icon, name, onPick }) {
  return (
    <label className={`qs-opt${on ? ' on' : ''}`}><Tile icon={icon} tone={on ? 'solid' : 'gray'} />
      <span className="flex-grow-1"><span className="d-block fw-semibold">{title}</span><span className="d-block small text-body-secondary">{desc}</span></span>
      <input className="form-check-input mt-0 flex-shrink-0" type="radio" name={name} checked={on} onChange={onPick} /></label>
  )
}

// #24: one wording for the payment choice, on the cart and on the Pay page
export const PAY_OPTS = (label) => [
  ['Online', 'Pay online', 'Card, online banking or e-wallet, on this phone after staff confirm.', 'credit-card'],
  ['Cash', 'Pay at the counter', `Cash or card. Quote table ${label || ''} to the cashier.`, 'cash']]
export const PAY_KEY = (token) => `qs_paywith_${token}`

// Rounding to 5 sen (API.md §13): "+0.02" / "−0.02"
export const roundingText = (r) => `${Number(r) > 0 ? '+' : '−'}${Math.abs(Number(r)).toFixed(2)}`

// The lines under the total when the bill is rounded to 5 sen (API.md §13):
// Total (before rounding) · Rounding adj. (hidden at 0.00) · Amount to pay
export function RoundingLines({ b, big = true }) {
  return <>
    {Number(b.rounding) !== 0 && <Kv a="Rounding adj." b={roundingText(b.rounding)} />}
    <Kv a="Amount to pay" b={rm(b.total)} cls={big ? 'fs-5 fw-semibold' : 'fw-semibold'} />
  </>
}

// `round`: a bill or receipt from the API with bill_total, rounding and total
export function Totals({ rows, total, round }) {
  const rounded = round && round.bill_total !== undefined
  return (
    <div className="d-flex flex-column gap-1 small">
      {rows.map(([a, b, cls]) => <Kv key={a} a={a} b={b} cls={cls || ''} />)}
      <hr className="my-1" />
      {rounded
        ? <><Kv a="Total" b={rm(round.bill_total)} cls="fw-semibold" /><RoundingLines b={round} /></>
        : <Kv a="Total" b={total} cls="fs-5 fw-semibold" />}
    </div>
  )
}

function CartItem({ l, onQty, onNote, onRemove }) {
  const [editing, setEditing] = useState(false)
  const [note, setNote] = useState(l.note || '')
  return (
    <div className="d-flex flex-column gap-2 pb-3 border-bottom">
      <div className="d-flex justify-content-between fw-medium"><span>{l.name}</span><span>{rm(Number(l.price) * l.quantity)}</span></div>
      <div className="d-flex justify-content-between align-items-center">
        <Step q={l.quantity} min={l.quantity <= 1} max={l.quantity >= 20} label={`Quantity of ${l.name}`}
          onDec={() => onQty(l.quantity - 1)} onInc={() => onQty(l.quantity + 1)} />
        <Btn kind="link" onClick={onRemove} aria-label={`Remove ${l.name}`}>Remove</Btn></div>
      {editing ? (
        <div className="d-flex gap-2"><input className="form-control" maxLength={100} value={note} aria-label={`Note for ${l.name}`}
          placeholder="For example less spicy" onChange={(e) => setNote(e.target.value)} />
          <Btn kind="outline-secondary" onClick={() => { onNote(note.trim()); setEditing(false) }}>Save</Btn></div>
      ) : l.note ? (
        <div className="qs-note"><I n="chat-left-text" /><span>{l.note}</span><Btn kind="link" onClick={() => setEditing(true)} aria-label={`Edit note for ${l.name}`}>Edit</Btn></div>
      ) : <Btn kind="link" i="plus-lg" c="align-self-start px-0" onClick={() => setEditing(true)}>Add a note for the kitchen</Btn>}
    </div>
  )
}

export default function Cart() {
  const { token } = useParams()
  const nav = useNavigate()
  const menu = useLoad(() => pub.get('/api/public/menu', { table_token: token }), [token])
  const call = usePolling(() => pub.get('/api/public/service-requests', { table_token: token }), [token])
  const [cart, setQty, setCart] = useCart(token)
  // #24: no default; the choice sits above the totals and is remembered for the Pay page
  const [method, setMethodState] = useState(() => { try { return sessionStorage.getItem(PAY_KEY(token)) || '' } catch { return '' } })
  const setMethod = (m) => { setMethodState(m); setNoMethod(false); try { sessionStorage.setItem(PAY_KEY(token), m) } catch { /* private mode */ } }
  const [noMethod, setNoMethod] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  const lines = Object.values(cart)
  const label = menu.data?.table.label
  const rates = menu.data?.rates || { service_charge_rate: 0, sst_rate: 0 }
  const sub = lines.reduce((a, l) => a + Number(l.price) * l.quantity, 0)
  const b = bill(sub, rates.service_charge_rate, rates.sst_rate)
  const pct = (x) => `${Number(x)}%`

  const send = async () => {
    if (!method) { setNoMethod(true); document.getElementById('pay-how')?.scrollIntoView({ behavior: 'smooth', block: 'center' }); return }
    setBusy(true); setErr(null)
    try {
      const r = await pub.post('/api/public/orders', { table_token: token, payment_method: method,
        items: lines.map((l) => ({ item_id: l.item_id, quantity: l.quantity, note: l.note || null })) })
      setCart({}); saveTicket(r.ticket)
      try { sessionStorage.removeItem(`qs_cart_${token}`) } catch { /* private mode */ }   // page unmounts before the effect writes {}
      nav(`/t/${token}/order/${r.order.order_id}`, { replace: true })
    } catch (e) { setErr(e.status === 410 ? 'This QR code has expired' : e.message) } finally { setBusy(false) }
  }
  const callWaiter = async () => { try { await pub.post('/api/public/service-requests', { table_token: token }) } catch { /* open */ } call.refresh() }

  if (menu.error?.status === 410) return <ExpiredQr />          // bad or old table link (#15)
  return (
    <CustomerPage head={<CustomerHeader back={`/t/${token}`} sub={label ? `Table ${label}` : ''} call={call.data?.open ? 'called' : !!label} onCall={callWaiter} />}
      bar={lines.length > 0 ? <Btn lg block dis={busy} onClick={send}>{menu.data ? `Send order · ${rm(b.total)}` : 'Send order'}</Btn>
        : <Btn kind="outline-primary" block onClick={() => nav(`/t/${token}`)}>Back to menu</Btn>}>
      <h1 className="fs-4">Your order</h1>
      {err && <Alert tone="danger" title={err} />}
      {lines.length === 0 && <Alert tone="secondary" icon="cart" title="Your cart is empty" text="Add dishes from the menu, then send your order here." />}
      {lines.map((l) => (
        <CartItem key={l.item_id} l={l} onQty={(q) => setQty(l, q)} onRemove={() => setQty(l, 0)}
          onNote={(n) => setQty(l, l.quantity, n)} />
      ))}
      {lines.length > 0 && (
        <fieldset id="pay-how" className="d-flex flex-column gap-2" aria-describedby={noMethod ? 'pay-how-err' : undefined}>
          <legend className="fs-6 fw-semibold mb-0">How will you pay?</legend>
          {noMethod && <div id="pay-how-err" className="small text-danger" role="alert"><I n="exclamation-circle" /> Choose how you will pay, then send your order.</div>}
          {PAY_OPTS(label).map(([m, t, d, ic]) => <Opt key={m} on={method === m} title={t} desc={d} icon={ic} name="how" onPick={() => setMethod(m)} />)}
          <div className="small text-body-secondary">You can still change this when you pay.</div>
        </fieldset>
      )}
      {/* no amounts until the service charge and SST rates are loaded, so the subtotal never shows as the total (#56) */}
      {lines.length > 0 && menu.data && <Totals rows={[['Subtotal', rm(b.subtotal)], [`Service charge (${pct(rates.service_charge_rate)})`, rm(b.service_charge)],
        [`SST (${pct(rates.sst_rate)})`, rm(b.sst)]]} total={rm(b.total)} round={b} />}
    </CustomerPage>
  )
}
