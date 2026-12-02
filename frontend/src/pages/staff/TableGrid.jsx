// Board: staff → table-grid (Live grid, Waiter call, Table detail, Counter tablet). FR-TB-02, FR-TB-05.
// Polled every 5 s (NFR-02).
import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { get, post } from '../../api/client'
import { Badge, Btn, I, Kv, Modal, Reward, Upd, rm } from '../../components/lib'
import { STALE_MIN, fmtAgo, fmtDur, fmtTime } from '../../components/format'
import { useLoad, usePolling } from '../../components/usePolling'
import PaymentPanel, { PaidPanel, PendingAlert, fromPhoneText } from '../../components/PaymentPanel'
import { CounterBanner, StaffPage, useFrame, useStaffData } from '../../layout/frames'
import { RoundingLines } from '../customer/Cart'

const CLS = { Free: '', 'Waiting for food': 'food', 'Awaiting payment': 'pay' }
const TONE = { 'Waiting for food': 'wait', 'Awaiting payment': 'brand', Free: 'outline' }
const PAYING = { Cash: 'At the counter', Online: 'Online' }

function Tile({ t, sel, onOpen }) {
  const cls = CLS[t.status]
  // §12: a customer waiting at the counter keeps the Awaiting-payment colour with "at counter · N min"
  const line = t.at_counter ? `at counter · ${fmtDur(t.at_counter_minutes ?? 0)}`
    : t.status === 'Waiting for food' ? (t.to_confirm ? `To confirm · ${fmtDur(t.minutes_waiting)}` : fmtDur(t.minutes_waiting))
      : t.status === 'Awaiting payment' ? rm(t.amount) : 'Free'
  // #35: open for hours is probably a table nobody closed; flag it instead of showing a normal clock
  const stale = cls === 'food' && t.minutes_waiting >= STALE_MIN
  return (
    <button type="button" onClick={() => onOpen(t)} title={stale ? `Waiting ${fmtDur(t.minutes_waiting)}: check this table` : undefined} className={`qs-t${cls ? ' ' + cls : ''}${t.open_call_id ? ' call' : ''}${sel ? ' sel' : ''}`}>
      <b>{t.label}</b>
      <span>{cls === 'food' && <I n={stale ? 'exclamation-triangle-fill' : 'clock-fill'} />}{stale && <span className="visually-hidden">Over {STALE_MIN / 60} hours: </span>}{cls === 'pay' && <I n="wallet-fill" />}{line}</span>
      {t.open_call_id && <span className="bell" aria-label="Waiter called"><I n="bell-fill" /></span>}
    </button>
  )
}

const Legend = () => (
  <div className="qs-legend"><span><i />Free</span><span><i className="food" />Waiting for food</span><span><i className="pay" />Awaiting payment</span></div>
)

function Grid({ g, sel, onOpen }) {
  return g.areas.map((a) => (
    <section key={a.area}><h2 className="fs-6 mb-2">{a.area}</h2>
      <div className="qs-tgrid">{a.tables.map((t) => <Tile key={t.table_id} t={t} sel={sel === t.table_id} onOpen={onOpen} />)}</div></section>
  ))
}

function Top({ g, onDone, onTake }) {
  const counter = <CounterBanner requests={g.counter_requests} onTake={onTake} />
  if (g.open_calls.length) {
    return <>{counter}{g.open_calls.map((c) => (
      <div key={c.request_id} className="alert alert-warning d-flex align-items-center gap-2 mb-0" role="alert">
        <span className="qs-ai"><I n="bell-fill" /></span>
        <div className="flex-grow-1"><div className="fw-semibold">{c.label} is calling a waiter</div><div className="small">{fmtAgo(c.minutes_ago)} · {c.area}</div></div>
        <Btn kind="outline-secondary" sm onClick={() => onDone(c.request_id)}>Done</Btn></div>
    ))}</>
  }
  return <>{counter}<div className="d-flex justify-content-between align-items-center"><div className="fw-medium">{g.open} of {g.total} tables open</div><Upd /></div></>
}

// Order lines of the table's unpaid orders. Lines of orders still waiting to be confirmed are not in the
// total, so they are listed apart, marked, without an amount (#44).
const isPending = (o) => o.status === 'Pending'
const pendingIds = (b) => b.orders.filter(isPending).map((o) => o.order_id)
// QA run 4: a table whose every order still waits for staff is not waiting for food yet
const StatusBadge = ({ b }) => (b.status === 'Waiting for food' && b.orders.length > 0 && b.orders.every(isPending)
  ? <Badge tone="wait">To confirm</Badge> : <Badge tone={TONE[b.status]}>{b.status}</Badge>)
const line = (o, l, k, notes, muted) => (
  <div key={`${o.order_id}-${l.item_id}-${l.is_reward}-${k}`}>
    <Kv a={l.is_reward ? <>{l.quantity} × {l.name} <Reward price={false} /></> : `${l.quantity} × ${l.name}`} b={muted ? '' : rm(l.line_total)} />
    {notes && l.note && <div className="small text-body-secondary">{l.note}</div>}
  </div>
)
const Lines = ({ b, notes }) => {
  const pend = b.orders.filter(isPending)
  return <>
    {b.orders.filter((o) => !isPending(o)).flatMap((o) => o.lines.map((l, k) => line(o, l, k, notes)))}
    {pend.length > 0 && <div className="d-flex flex-column gap-1 text-body-secondary border-start border-3 ps-2 mt-1">
      <div className="small fw-semibold"><I n="hourglass-split" /> Waiting to confirm · not in the total</div>
      {pend.flatMap((o) => o.lines.map((l, k) => line(o, l, k, notes, true)))}</div>}
  </>
}
// Take payment opens only when something is billable and nothing is waiting to be confirmed (#44)
const canPay = (b) => b.orders.some((o) => !isPending(o)) && pendingIds(b).length === 0

// A redeemed reward is stored as its own order; the header names only the customer's own orders.
const orderLine = (b) => {
  const own = b.orders.filter((o) => !o.lines.every((l) => l.is_reward))
  return (own.length ? own : b.orders)
    .map((o) => `Order #${o.order_id} · ${o.confirmed_at ? `confirmed ${fmtTime(o.confirmed_at)}` : 'waiting to confirm'}`).join(' · ')
}

function useActions(b, onPay) {
  const nav = useNavigate()
  return {
    pay: onPay,                         // payment opens right here, beside the grid
    edit: () => nav('/orders'),
  }
}

// Phone: bottom sheet (detail → take payment → paid)
function DetailSheet({ b, mode, paid, onPay, onPaid, onBackToDetail, onClose }) {
  const a = useActions(b, onPay)
  const paying = b.orders.length ? PAYING[b.orders[b.orders.length - 1].payment_method] : ''
  if (paid) return <Modal title={`${b.label} paid`} sheet onClose={onClose}><PaidPanel r={paid} onDone={onClose} /></Modal>
  if (mode === 'pay') {
    return (
      <Modal title={`Take payment · ${b.label}`} sheet onClose={onClose}>
        <Btn kind="link" c="p-0 align-self-start" i="arrow-left" onClick={onBackToDetail}>Back to table</Btn>
        <PaymentPanel tableId={b.table_id} onPaid={onPaid} />
      </Modal>
    )
  }
  return (
    <Modal title={`${b.label} · ${b.area}`} sheet onClose={onClose}
      foot={<><Btn kind="outline-secondary" onClick={a.edit}>Edit order</Btn><Btn i="cash" dis={!canPay(b)} onClick={a.pay}>Take payment</Btn></>}>
      <div className="d-flex justify-content-between align-items-center"><span className="small text-body-secondary">{orderLine(b)}</span>
        <StatusBadge b={b} /></div>
      <div className="d-flex flex-column gap-1"><Lines b={b} /></div>
      <hr className="my-0" />
      <Kv a="Amount to pay" b={rm(b.total)} cls="fw-semibold" />
      <Kv a={<span className="text-body-secondary">Will pay</span>} b={paying} />
      <PendingAlert ids={pendingIds(b)} />
    </Modal>
  )
}

// Counter tablet and owner PC: the selected table beside the grid (detail → take payment → paid)
function Aside({ b, mode, paid, onPay, onPaid, onBackToDetail, onDone }) {
  const a = useActions(b, onPay)
  if (paid) return <><h2 className="fs-4">{b.label} · {b.area}</h2><PaidPanel r={paid} onDone={onDone} /></>
  if (mode === 'pay') {
    return (
      <>
        <div className="d-flex align-items-center gap-2"><button type="button" className="btn btn-outline-secondary btn-sm" aria-label="Back to table" onClick={onBackToDetail}><I n="arrow-left" /></button>
          <h2 className="fs-4 mb-0">Take payment · {b.label}</h2></div>
        <PaymentPanel tableId={b.table_id} onPaid={onPaid} />
      </>
    )
  }
  return (
    <>
      <div className="d-flex justify-content-between align-items-center"><h2 className="fs-4">{b.label} · {b.area}</h2><StatusBadge b={b} /></div>
      <div className="small text-body-secondary">{orderLine(b)}</div>
      <div className="d-flex flex-column gap-1"><Lines b={b} notes /></div>
      <hr className="my-1" />
      <div className="d-flex flex-column gap-1 small">
        <Kv a="Subtotal" b={rm(b.subtotal)} />
        {Number(b.discount) > 0 && <Kv a={`Voucher ${b.voucher_code}`} b={`−${rm(b.discount)}`} cls="text-primary fw-medium" />}
        <Kv a={`Service charge (${Number(b.service_charge_rate)}%)`} b={rm(b.service_charge)} />
        <Kv a={`SST (${Number(b.sst_rate)}%)`} b={rm(b.sst)} />
        {Number(b.membership_fee) > 0 && <Kv a="Membership fee" b={rm(b.membership_fee)} />}</div>
      {(b.voucher_code || b.member_phone) && <div className="small text-body-secondary"><I n="phone" /> {fromPhoneText(b.voucher_code, b.member_phone)} from the customer's phone.</div>}
      <Kv a="Total" b={rm(b.bill_total ?? b.total)} cls="fw-semibold" /><RoundingLines b={b} />
      <div className="mt-auto d-flex flex-column gap-2"><PendingAlert ids={pendingIds(b)} />
        <Btn lg block i="cash" dis={!canPay(b)} onClick={a.pay}>Take payment</Btn>
        <Btn kind="outline-secondary" block onClick={a.edit}>Edit order</Btn></div>
    </>
  )
}

export default function TableGrid() {
  const frame = useFrame()
  const { data: g, refresh } = usePolling(() => get('/api/tables/status'))
  const [open, setOpen] = useState(null)           // table_id
  const [mode, setMode] = useState('detail')       // detail | pay
  const [paid, setPaid] = useState(null)           // payment just recorded
  const { refreshLow } = useStaffData()
  // the selected table's bill reloads on every 5 s poll, with the tiles (#11)
  const bill = useLoad(() => (open ? get(`/api/tables/${open}/bill`) : Promise.resolve(null)), [open, g])
  const wide = frame === 'ct' || frame === 'pc'    // tablet and PC: detail beside the grid; phone: detail sheet

  // No table is pre-selected: the cashier picks the one in front of them, so a payment can't go to the wrong table (#25)
  const select = (id) => { setOpen(id); setMode('detail'); setPaid(null) }
  // "Take payment" from a counter banner: open that table straight on its payment panel
  const [params, setParams] = useSearchParams()
  const take = (id) => { setOpen(id); setMode('pay'); setPaid(null) }
  useEffect(() => {
    const id = Number(params.get('pay'))
    if (id) { take(id); setParams({}, { replace: true }) }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params])
  const done = async (id) => { await post(`/api/service-requests/${id}/done`); refresh() }
  const onOpen = (t) => { if (t.status !== 'Free' || wide) select(t.table_id) }
  const flow = { mode, paid, onPay: () => setMode('pay'), onBackToDetail: () => setMode('detail'),
    onPaid: (r) => { setPaid(r); refreshLow(); refresh() } }
  const finish = () => { setPaid(null); setMode('detail'); setOpen(null); refresh() }
  const body = g && <><Top g={g} onDone={done} onTake={take} /><Legend /><Grid g={g} sel={wide ? open : null} onOpen={onOpen} /></>
  const b = bill.data
  const side = paid && b ? <Aside b={b} {...flow} onDone={finish} />
    : b && b.orders.length > 0 ? <Aside b={b} {...flow} onDone={finish} /> : null

  if (frame === 'ct') {
    return <StaffPage title="Tables" tab="Tables" ctBody={<><div>{body}</div><aside>{side || <div className="small text-body-secondary">Choose a table to see its order and take payment.</div>}</aside></>} />
  }
  if (frame === 'pc') {
    return (
      <StaffPage title="Tables" act="Tables">
        <div className="qs-split"><div className="d-flex flex-column gap-3">{body}</div>
          <aside className="qs-split-aside">{side || <div className="small text-body-secondary">Choose a table to see its order and take payment.</div>}</aside></div>
      </StaffPage>
    )
  }
  return (
    <StaffPage title="Tables" tab="Tables" act="Tables"
      modal={open && b && (b.orders.length > 0 || paid) && <DetailSheet b={b} {...flow} onClose={finish} />}>
      {body}
    </StaffPage>
  )
}
