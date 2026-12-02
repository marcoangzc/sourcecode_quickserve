// Counter payment for one table: bill, voucher, member (check / join), Cash or Card (terminal),
// cash tendered with change. Used on Take payment and inside the Tables page (beside the grid).
import { useEffect, useRef, useState } from 'react'
import { get, post } from '../api/client'
import { useNavigate } from 'react-router-dom'
import QrImage from './QrImage'
import { MemberBox } from './MemberBox'
import { Alert, Btn, Field, I, Kv, Reward, rm } from './lib'
import { useLoad } from './usePolling'
import { RoundingLines } from '../pages/customer/Cart'

function quick(total) {
  const t = Number(total)
  const up = (n) => Math.ceil((t + 0.001) / n) * n
  return [...new Set([up(10), up(50), up(100)])].filter((x) => x > t).slice(0, 3)
}

// "Voucher and member phone" / "Member phone" (capitalised whichever comes first, #53)
export const fromPhoneText = (voucher, phone) => {
  const s = [voucher && 'voucher', phone && 'member phone'].filter(Boolean).join(' and ')
  return s.charAt(0).toUpperCase() + s.slice(1)
}

// #44: a table pays once for everything, so nothing can be recorded while one of its orders waits to be
// confirmed. Uses the staff bill's pending_orders when the backend sends it; until then, the table's
// orders from GET /api/orders?status=Pending.
export function usePendingOrders(tableId, bill) {
  const hasField = !!bill && Array.isArray(bill.pending_orders)
  const fallback = useLoad(() => (tableId && bill && !hasField ? get('/api/orders', { status: 'Pending' }) : Promise.resolve(null)),
    [tableId, bill, hasField])
  if (hasField) return bill.pending_orders
  return (fallback.data?.orders || []).filter((o) => String(o.table_id) === String(tableId)).map((o) => o.order_id)
}

// "Confirm or reject order #12 first", with a way to the Orders page
export function PendingAlert({ ids }) {
  const nav = useNavigate()
  if (!ids.length) return null
  return (
    <div className="alert alert-warning d-flex align-items-center gap-2 mb-0" role="status">
      <span className="qs-ai"><I n="hourglass-split" /></span>
      <div className="flex-grow-1"><div className="fw-semibold">Confirm or reject order #{ids.join(', #')} first</div>
        <div className="small">The table pays once for everything. Payment opens when no order is waiting.</div></div>
      <Btn kind="outline-secondary" sm onClick={() => nav('/orders')}>Orders</Btn>
    </div>
  )
}

export default function PaymentPanel({ tableId, onPaid, onMissing }) {
  const [code, setCode] = useState('')
  const [applied, setApplied] = useState('')
  const [phoneIn, setPhoneIn] = useState('')
  const [phone, setPhone] = useState('')
  const [joinName, setJoinName] = useState('')
  const [join, setJoin] = useState('')
  const [method, setMethod] = useState('Cash')       // Cash, or Card on the shop's card terminal
  const [cash, setCash] = useState('')
  const [err, setErr] = useState(null)              // cash tendered: shown under the field
  const [fail, setFail] = useState(null)            // anything else (e.g. 409 pending order): page-level alert with the server's hint (#3)
  const [busy, setBusy] = useState(false)
  const b = useLoad(() => (tableId ? get(`/api/bill/${tableId}`, { voucher_code: applied, member_phone: phone, join_name: join }) : Promise.resolve(null)),
    [tableId, applied, phone, join])
  const clearPhone = () => { setPhone(''); setPhoneIn(''); setJoin(''); setJoinName('') }
  const bill = b.data
  // #40: the voucher and member phone the customer typed on the Pay page before choosing "Pay at the counter"
  // are filled in once per table, so the cashier does not have to ask again
  const filled = useRef(null)
  const fromPhone = bill?.counter
  useEffect(() => {
    if (!bill || filled.current === tableId) return
    filled.current = tableId
    const c = bill.counter
    if (!c) return
    if (c.voucher_code && !applied) { setCode(c.voucher_code); setApplied(c.voucher_code) }
    if (c.member_phone && !phone) {
      setPhoneIn(c.member_phone); setPhone(c.member_phone)
      if (c.join_name) { setJoinName(c.join_name); setJoin(c.join_name) }     // joining on the Pay page (fee on the bill)
    }
  }, [bill, tableId, applied, phone])
  const vErr = bill?.errors.voucher_code
  const pending = usePendingOrders(tableId, bill)
  const total = bill ? Number(bill.total) : 0
  const change = cash !== '' && Number(cash) >= total ? Number(cash) - total : null
  const ready = method === 'Card' || change !== null
  // too little cash: say how much is missing instead of only disabling the button (#31)
  const short = method === 'Cash' && cash !== '' && !Number.isNaN(Number(cash)) && Number(cash) < total ? total - Number(cash) : null
  const record = async () => {
    setBusy(true); setErr(null); setFail(null)
    try {
      const r = await post('/api/payments/cash', { table_id: Number(tableId), voucher_code: bill.voucher ? applied : null,
        member_phone: bill.member || bill.join ? phone : null, join_name: bill.join ? join : null, method,
        cash_tendered: method === 'Cash' ? cash : null })
      onPaid({ ...r, method, label: bill.table.label })
    } catch (e) {
      if (e.fields?.cash_tendered) setErr(e.fields.cash_tendered)
      else setFail({ title: e.message, text: e.hint || e.fields?.voucher_code || e.fields?.member_phone })
    } finally { setBusy(false) }
  }
  // #51: a bad table id says so (and the page can drop it from the URL); an empty bill says there is nothing to pay
  const missing = b.error && (b.error.status === 404 || b.error.status === 400)
  useEffect(() => { if (missing && onMissing) onMissing() }, [missing, onMissing])
  if (!bill && b.error) {
    return missing ? <Alert tone="secondary" icon="search" title="Table not found" text="Choose a table from the list." />
      : <Alert tone="danger" title="Could not load the bill" text={b.error.message} />
  }
  if (!bill) return null
  if (!bill.lines.length) {
    return pending.length ? <PendingAlert ids={pending} />
      : <Alert tone="secondary" icon="check2-circle" title={`${bill.table.label} has nothing to pay`}
        text="Its orders are paid, or none are confirmed yet." />
  }
  return (
    <div className="d-flex flex-column gap-3">
      <div className="card"><div className="card-body d-flex flex-column gap-2 p-3">
        <div className="d-flex flex-column gap-1 small">
          {bill.lines.map((l) => <Kv key={`${l.item_id}-${l.is_reward}`} a={l.is_reward ? <>{l.quantity} × {l.name} <Reward price={false} /></> : `${l.quantity} × ${l.name}`} b={rm(l.line_total)} />)}
          <hr className="my-1" /><Kv a="Subtotal" b={rm(bill.subtotal)} />
          {Number(bill.discount) > 0 && <Kv a={`Voucher ${bill.voucher.code}`} b={`−${rm(bill.discount)}`} cls="text-primary fw-medium" />}
          <Kv a={`Service charge (${Number(bill.service_charge_rate)}%)`} b={rm(bill.service_charge)} /><Kv a={`SST (${Number(bill.sst_rate)}%)`} b={rm(bill.sst)} />
          {Number(bill.membership_fee) > 0 && <Kv a="Membership fee" b={rm(bill.membership_fee)} />}</div>
        {bill.bill_total !== undefined
          ? <><Kv a="Total" b={rm(bill.bill_total)} cls="fw-semibold" /><RoundingLines b={bill} /></>
          : <Kv a="Total" b={rm(bill.total)} cls="fs-5 fw-semibold" />}</div></div>
      {fromPhone && <div className="small text-body-secondary"><I n="phone" /> {fromPhoneText(fromPhone.voucher_code, fromPhone.member_phone)} filled in from the customer's phone.</div>}
      <div className={`d-flex gap-2 ${vErr ? 'align-items-start' : 'align-items-end'}`}>
        <Field label="Voucher code" value={code} onChange={setCode} ph="Enter code" c="flex-grow-1" err={vErr} autoCapitalize="characters" />
        <div style={vErr ? { paddingTop: 25 } : undefined}><Btn kind="outline-primary" onClick={() => setApplied(code.trim())}>Apply</Btn></div></div>
      <MemberBox b={bill} who="customer" phoneIn={phoneIn} setPhoneIn={setPhoneIn} check={() => { setPhone(phoneIn.trim()); setJoin('') }}
        clear={clearPhone} joinName={joinName} setJoinName={setJoinName} onJoin={() => setJoin(joinName.trim())} />
      <div className="btn-group w-100" role="group" aria-label="Payment method">
        {[['Cash', 'cash'], ['Card', 'credit-card']].map(([m, ic]) => (
          <button key={m} type="button" className={`btn ${method === m ? 'btn-primary' : 'btn-outline-secondary'}`} aria-pressed={method === m}
            onClick={() => { setMethod(m); setErr(null); setFail(null) }}><I n={ic} /> {m === 'Card' ? 'Card (terminal)' : 'Cash'}</button>))}</div>
      {method === 'Card' && <div className="small text-body-secondary">Charge {rm(total)} on the card terminal first, then record it here.</div>}
      {method === 'Cash' && <Field label="Cash tendered" value={cash} onChange={(v) => { setCash(v); setErr(null) }} pre="RM" ph="0.00" inputMode="decimal" err={err || (short !== null ? `${rm(short)} short` : null)} />}
      {method === 'Cash' && <div className="d-flex gap-2">
        {[['Exact', total], ...quick(total).map((n) => [`RM${n}`, n])].map(([l, v]) => (
          <button key={l} type="button" className={`btn ${Number(cash) === v ? 'btn-primary' : 'btn-outline-secondary'} flex-fill`} onClick={() => setCash(v.toFixed(2))}>{l}</button>))}</div>}
      {method === 'Cash' && change !== null && <div className="alert alert-primary mb-0"><Kv a="Change to give" b={rm(change)} cls="fs-4 fw-semibold" /></div>}
      {fail && <Alert tone="danger" title={fail.title} text={fail.text} />}
      <PendingAlert ids={pending} />
      <Btn lg block onClick={record} dis={busy || !bill.lines.length || !!vErr || !ready || pending.length > 0}>{method === 'Card' ? `Record card payment · ${bill.table.label} · ${rm(total)}` : `Record cash payment · ${bill.table.label} · ${rm(total)}`}</Btn>
    </div>
  )
}

// After recording: change to give, and the receipt QR for a customer who did not order on their phone
export function PaidPanel({ r, onDone, onOpen }) {
  const link = `${window.location.origin}/r/${r.receipt_token}`
  return (
    <div className="d-flex flex-column gap-3">
      <div className="alert alert-primary mb-0 d-flex align-items-center gap-2"><I n="check-circle-fill" />
        <div><div className="fw-semibold">{r.label} paid {rm(r.total)}</div><div className="small">{r.method === 'Card' ? 'Card' : 'Cash'} · receipt opens on the customer's phone if they ordered there</div></div></div>
      {r.method === 'Cash' && Number(r.change) > 0 && <Kv a="Change to give" b={rm(r.change)} cls="fs-4 fw-semibold" />}
      <div className="d-flex align-items-center gap-3 border rounded p-3"><QrImage value={link} size={120} alt="Receipt QR code" />
        <div className="small"><div className="fw-medium">Customer scans for the e-receipt</div><div className="text-body-secondary">Works later too.</div></div></div>
      <div className="d-flex gap-2">{onOpen && <Btn kind="outline-secondary" onClick={onOpen}>Open receipt</Btn>}<Btn c="flex-grow-1" onClick={onDone}>Done</Btn></div>
    </div>
  )
}
