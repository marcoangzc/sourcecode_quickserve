// Board: customer → payment (Bill, Member found, Bill with a reward, Voucher expired, Failed,
// Cash at counter). FR-PY-01. Voucher and member phone are optional; points are never a discount.
import { useEffect, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { pub } from '../../api/client'
import { Alert, Badge, Btn, Field, I, Kv, Reward, Tile, Upd, rm } from '../../components/lib'
import { fmtInt } from '../../components/format'
import { usePolling } from '../../components/usePolling'
import { CustomerHeader, CustomerPage } from '../../layout/frames'
import { ExpiredQr } from './CustomerMenu'
import { Opt, PAY_KEY, PAY_OPTS, Totals } from './Cart'
import { usePaidRedirect } from '../../components/paidTicket'
import { MemberBox } from '../../components/MemberBox'

const SANDBOX = <div className="small text-secondary text-center">Sandbox payment. No real money is charged.</div>

export const Items = ({ lines }) => (
  <div className="d-flex flex-column gap-1 small">{lines.map((l) => (
    <Kv key={`${l.item_id}-${l.is_reward}`} a={l.is_reward ? <>{l.quantity} × {l.name} <Reward price={false} /></> : `${l.quantity} × ${l.name}`} b={rm(l.line_total)} />))}</div>
)

export const billRows = (b) => [['Subtotal', rm(b.subtotal)],
  ...(Number(b.discount) > 0 ? [[`Voucher ${b.voucher?.code || b.voucher_code}`, `−${rm(b.discount)}`, 'text-primary fw-medium']] : []),
  [`Service charge (${Number(b.service_charge_rate)}%)`, rm(b.service_charge)], [`SST (${Number(b.sst_rate)}%)`, rm(b.sst)],
  ...(Number(b.membership_fee) > 0 ? [['Membership fee', rm(b.membership_fee)]] : [])]

// #40: the voucher and member phone typed on the Pay page go with the request, so the cashier sees them filled in
function CashWait({ token, label, onCard, phone, voucher, joinName, call, onCall }) {
  const nav = useNavigate()
  const [intent, setIntent] = useState(null)
  useEffect(() => {
    pub.post('/api/public/payments/cash-intent', { table_token: token, member_phone: phone || null, voucher_code: voucher || null,
      join_name: joinName || null }).then(setIntent).catch(() => {})
  }, [token, phone, voucher, joinName])
  usePolling(async () => {
    if (!intent) return null
    const r = await pub.get(`/api/public/payments/wait/${intent.intent}`)
    if (r.paid) nav(`/r/${r.receipt_token}`, { replace: true })
    return r
  }, [intent])
  return (
    <CustomerPage head={<CustomerHeader back={onCard} sub={`Table ${label}`} call={call} onCall={onCall} />} bar={<Btn kind="outline-primary" block onClick={onCard}>Pay by card or e-wallet instead</Btn>}>
      <div className="text-center d-flex flex-column align-items-center gap-0 pt-3"><div className="text-body-secondary">
        {phone || voucher ? `Tell the cashier your table number. Your ${[voucher && 'voucher', phone && 'member phone'].filter(Boolean).join(' and ')} ${phone && voucher ? 'are' : 'is'} already sent to them.` : 'Tell the cashier your table number (and your phone number for points)'}</div>
        <div className="qs-big text-primary">{label}</div><div className="fs-5 fw-semibold">{intent ? `${rm(intent.total)} to pay` : ''}</div></div>
      <Alert tone="warning" title="Waiting for payment at the counter" text="Your receipt opens here after you pay." />
      {intent && <Items lines={intent.lines} />}
      <div className="text-center"><Upd /></div>
    </CustomerPage>
  )
}

export default function Pay() {
  const { token } = useParams()
  const [params] = useSearchParams()
  const failed = params.get('failed') === '1'
  usePaidRedirect()                       // paid at the counter (cash or card) → receipt opens here
  const nav = useNavigate()
  const saved = (() => { try { return JSON.parse(sessionStorage.getItem(`qs_pay_${token}`)) || {} } catch { return {} } })()
  const [code, setCode] = useState(saved.code || '')
  const [applied, setApplied] = useState(saved.code || '')
  const [phoneIn, setPhoneIn] = useState(saved.phone || '')   // what is typed
  const [phone, setPhone] = useState(saved.phone || '')       // what was checked (any format: 0123456789, 012-345 6789)
  const [joinName, setJoinName] = useState('')
  const [join, setJoin] = useState(saved.join || '')
  // Card, FPX and e-wallets are chosen on the gateway's own page (API.md §10): we only ask online vs counter.
  // #24: start from what was chosen in the cart, so the customer is not asked again from scratch
  const cartPick = (() => { try { return sessionStorage.getItem(PAY_KEY(token)) } catch { return null } })()
  const [method, setMethod] = useState((saved.method || cartPick) === 'Cash' ? 'Cash' : 'Online')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  // "Waiting for payment at the counter" survives a reload or the phone waking up (#29), until the table pays
  // (the QR is then replaced and this token expires) or the customer switches back to paying online
  const cashKey = `qs_cashwait_${token}`
  const [cashMode, setCashModeState] = useState(() => { try { return sessionStorage.getItem(cashKey) === '1' } catch { return false } })
  const setCashMode = (on) => {
    try { if (on) sessionStorage.setItem(cashKey, '1'); else sessionStorage.removeItem(cashKey) } catch { /* private mode */ }
    setCashModeState(on)
  }
  const { data: b, error, refresh } = usePolling(() => pub.get('/api/public/bill', { table_token: token, voucher_code: applied, member_phone: phone, join_name: join }), [token, applied, phone, join])
  const checkPhone = () => { setPhone(phoneIn.trim()); setJoin('') }
  const clearPhone = () => { setPhone(''); setPhoneIn(''); setJoin(''); setJoinName('') }
  const call = usePolling(() => pub.get('/api/public/service-requests', { table_token: token }), [token])
  const callWaiter = async () => { try { await pub.post('/api/public/service-requests', { table_token: token }) } catch { /* open */ } call.refresh() }
  useEffect(() => { try { sessionStorage.setItem(`qs_pay_${token}`, JSON.stringify({ code: applied, phone, join, method })) } catch { /* ignore */ } }, [token, applied, phone, join, method])
  if (error?.status === 410) return <ExpiredQr />
  if (!b) return <CustomerPage head={<CustomerHeader sub="" call={false} />} />
  if (cashMode) {
    return <CashWait token={token} label={b.table.label} onCard={() => { setCashMode(false); setMethod('Online') }}
      voucher={b.voucher ? applied : ''} phone={b.member || b.join ? phone : ''} joinName={b.join ? join : ''} call={call.data?.open ? 'called' : true} onCall={callWaiter} />
  }
  const vErr = b.errors.voucher_code
  const voucherOn = b.voucher && !vErr
  const pay = async () => {
    if (method === 'Cash') { setCashMode(true); return }
    setBusy(true); setErr(null)
    try {
      const r = await pub.post('/api/public/payments/online', { table_token: token, voucher_code: voucherOn ? applied : null,
        member_phone: b.member || b.join ? phone : null, join_name: b.join ? join : null })   // method: chosen on the gateway's page
      window.location.assign(r.checkout_url)
    } catch (e) { setErr(e.hint ? `${e.message} ${e.hint}` : e.message); setBusy(false) }
  }
  const empty = b.lines.length === 0
  return (
    <CustomerPage head={<CustomerHeader back={() => ((window.history.state?.idx ?? 0) > 0 ? nav(-1) : nav(`/t/${token}`))} sub={`Table ${b.table.label}`} call={call.data?.open ? 'called' : true} onCall={callWaiter} />}
      bar={<><Btn lg block i={method === 'Cash' ? undefined : 'lock'} dis={busy || empty || b.has_pending} onClick={pay}>
        {method === 'Cash' ? "I'll pay at the counter" : failed ? `Try again · ${rm(b.total)}` : `Pay ${rm(b.total)} online`}</Btn>{method !== 'Cash' && b.gateway?.test_mode && SANDBOX}</>}>
      <h1 className="fs-4">Your bill</h1>
      {/* Not paid at the gateway: declined OR cancelled, so the wording stays neutral (#17). Everything below stays. */}
      {failed && <Alert tone="warning" icon="info-circle" title="Payment not completed" text="You have not been charged. Try again, or choose to pay at the counter." />}
      {err && <Alert tone="danger" title={err} />}
      {b.has_pending && !empty && <Alert tone="warning" title="An order is waiting for staff to confirm"
        text="Pay after it is confirmed, so everything is paid in one bill." />}
      {empty && <Alert tone="secondary" title="Nothing to pay yet" text={b.has_pending ? 'Pay after staff confirm your order.' : 'Order from the menu first.'} />}
      <Items lines={b.lines} />
      <Totals rows={billRows(b)} total={rm(b.total)} round={b} />
      {/* "Pay with" right under the total so it is seen before paying (#30) */}
      <fieldset className="d-flex flex-column gap-2"><legend className="fs-6 fw-semibold mb-0">Pay with</legend>
        {PAY_OPTS(b.table.label).map(([m, t, d, ic]) => <Opt key={m} on={method === m} title={t} desc={m === 'Online' ? 'Card, online banking or e-wallet. You choose on the next page.' : d} icon={ic} name="pw" onPick={() => setMethod(m)} />)}
      </fieldset>
      {voucherOn ? (
        <div className="alert alert-primary d-flex align-items-center gap-2 mb-0"><span className="qs-ai"><I n="ticket-perforated" /></span>
          <div className="flex-grow-1"><div className="fw-semibold">{b.voucher.code} applied</div></div>
          <Btn kind="link" c="p-0" onClick={() => { setApplied(''); setCode('') }}>Remove</Btn></div>
      ) : (
        <div className={`d-flex gap-2 ${vErr ? 'align-items-start' : 'align-items-end'}`}>
          <Field label="Voucher code" value={code} onChange={setCode} ph="Enter code" c="flex-grow-1" err={vErr} autoCapitalize="characters" />
          <div style={vErr ? { paddingTop: 30 } : undefined}><Btn kind="outline-primary" onClick={() => { setApplied(code.trim()); refresh() }}>Apply</Btn></div></div>
      )}
      <MemberBox b={b} phoneIn={phoneIn} setPhoneIn={setPhoneIn} check={checkPhone} clear={clearPhone}
        joinName={joinName} setJoinName={setJoinName} onJoin={() => setJoin(joinName.trim())} />
    </CustomerPage>
  )
}
