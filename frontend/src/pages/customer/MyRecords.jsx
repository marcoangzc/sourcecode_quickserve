// Customer "My records" (API.md §11): this phone's receipts and unpaid orders from the last 90 days.
// No login: the browser's device id (X-Device-Id, sent by the pub client) is the key. Not on the board;
// built from the board's parts (customer header, cards, qs-list rows, badges, empty state).
import { Link, useNavigate } from 'react-router-dom'
import { pub } from '../../api/client'
import { Alert, Badge, Btn, Emp, I, Kv, rm } from '../../components/lib'
import { fmtTime } from '../../components/format'
import { usePolling } from '../../components/usePolling'
import { CustomerHeader, CustomerPage } from '../../layout/frames'

const TZ = 'Asia/Kuala_Lumpur'
const date = (iso) => new Date(iso).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric', timeZone: TZ })
  .replace(',', '').replace('Sept', 'Sep')
const when = (iso) => `${date(iso)}, ${fmtTime(iso)}`

// same words as "Your orders"
const STATUS = { Pending: ['Waiting to confirm', 'wait'], Confirmed: ['Preparing', 'brand'], Served: ['Served', 'tea'],
  Rejected: ['Not accepted', 'neutral'], Cancelled: ['Cancelled', 'neutral'] }
const RECEIPT = { Paid: ['Paid', 'brand'], Refunded: ['Refunded', 'neutral'], Voided: ['Voided', 'neutral'] }

function ReceiptRow({ r }) {
  const [label, tone] = RECEIPT[r.status] || [r.status, 'neutral']
  return (
    <Link to={`/r/${r.receipt_token}`} className="qs-rec">
      <span className="qs-rec-m"><span className="d-block fw-semibold">{when(r.paid_at)}</span>
        <span className="d-block small text-body-secondary">Table {r.table_label} · {r.receipt_no}</span></span>
      <span className="d-flex flex-column align-items-end gap-1">
        <span className={r.status === 'Voided' ? 'text-decoration-line-through text-body-secondary' : 'fw-semibold'}>{rm(r.total)}</span>
        <Badge tone={tone}>{label}</Badge></span>
      <I n="chevron-right" />
    </Link>
  )
}

// D60: paid online at the same moment as someone else at the table, so it was not added to a bill. Kept here so
// the customer can show the reference (and the card used) to staff and see when it is refunded.
function PaymentRow({ p }) {
  const refunded = p.status === 'resolved'
  return (
    <Link to={`/payment-check/${p.ref}`} className="qs-rec">
      <span className="qs-rec-m"><span className="d-block fw-semibold">{when(p.at)}</span>
        <span className="d-block small text-body-secondary">Table {p.table_label} · {p.paid_with || p.method_text}</span>
        <span className="d-block small text-body-secondary">Ref ends <span className="font-monospace">…{p.ref.slice(-8)}</span></span></span>
      <span className="d-flex flex-column align-items-end gap-1">
        <span className="fw-semibold">{rm(p.amount)}</span>
        <Badge tone={refunded ? 'neutral' : 'wait'}>{refunded ? 'Sorted out' : 'To be refunded'}</Badge></span>
      <I n="chevron-right" />
    </Link>
  )
}

function OrderRow({ o }) {
  const [label, tone] = STATUS[o.status] || [o.status, 'neutral']
  const off = o.status === 'Rejected' || o.status === 'Cancelled'
  return (
    <div className="card"><div className="card-body d-flex flex-column gap-1 small p-3">
      <div className="d-flex justify-content-between align-items-center gap-2">
        <span><span className="fw-semibold fs-6">Order #{o.order_id}</span> <span className="text-body-secondary">· Table {o.table_label}</span></span>
        <Badge tone={tone}>{label}</Badge></div>
      <div className="text-body-secondary">{when(o.created_at)}</div>
      {o.lines.map((l, k) => <Kv key={k} a={`${l.quantity} × ${l.name}`} b={off ? <s>{rm(l.line_total)}</s> : rm(l.line_total)} />)}
      {off && o.reason && <div className="text-body-secondary">Reason: {o.reason}</div>}
      {!off && <Kv a="Total incl. service charge and SST" b={rm(o.total)} cls="fw-semibold" />}
    </div></div>
  )
}

export default function MyRecords() {
  const nav = useNavigate()
  const { data: d, error, refresh } = usePolling(() => pub.get('/api/public/my-orders'), [], { interval: 15000 })
  const canBack = (window.history.state?.idx ?? 0) > 0
  const head = <CustomerHeader back={canBack ? () => nav(-1) : undefined} sub="" call={false} />
  const note = <p className="small text-body-secondary mb-0"><I n="phone" /> Kept on this phone only, for 90 days. Clearing the browser's data removes them; your receipt links still work.</p>

  if (error && !d) {
    return (
      <CustomerPage head={head} bar={<Btn kind="outline-primary" block i="arrow-repeat" onClick={refresh}>Try again</Btn>}>
        <h1 className="fs-4">My records</h1>
        <Alert tone="danger" title="Could not load your records" text={error.fields?.device || error.message} />
      </CustomerPage>
    )
  }
  if (!d) return <CustomerPage head={head}><h1 className="fs-4">My records</h1><div className="text-body-secondary" role="status">Loading…</div></CustomerPage>

  const open = d.orders.filter((o) => !o.receipt_token)
  const live = open.filter((o) => o.status !== 'Rejected' && o.status !== 'Cancelled')
  const off = open.filter((o) => o.status === 'Rejected' || o.status === 'Cancelled')
  const pays = d.payments || []
  const empty = d.receipts.length === 0 && open.length === 0 && pays.length === 0
  return (
    <CustomerPage head={head}>
      <h1 className="fs-4">My records</h1>
      {empty ? <div className="card"><Emp icon="receipt" title="No orders on this phone yet" text="Orders you send and bills you pay from this phone appear here." /></div> : <>
        {pays.length > 0 && <section aria-labelledby="rec-pays" className="d-flex flex-column gap-2">
          <h2 id="rec-pays" className="fs-6 mb-0">Online payments not added to a bill</h2>
          <div className="small text-body-secondary">Someone at your table paid at the same time. Staff refund this to the card or e-wallet you used; show them the reference if they ask.</div>
          <div className="card overflow-hidden">{pays.map((p) => <PaymentRow key={p.ref} p={p} />)}</div>
        </section>}
        {live.length > 0 && <section aria-labelledby="rec-open" className="d-flex flex-column gap-2">
          <h2 id="rec-open" className="fs-6 mb-0">Not paid yet</h2>
          {live.map((o) => <OrderRow key={o.order_id} o={o} />)}
        </section>}
        <section aria-labelledby="rec-receipts" className="d-flex flex-column gap-2">
          <h2 id="rec-receipts" className="fs-6 mb-0">Receipts</h2>
          {d.receipts.length > 0
            ? <div className="card overflow-hidden">{d.receipts.map((r) => <ReceiptRow key={r.receipt_token} r={r} />)}</div>
            : <div className="small text-body-secondary">No paid bills yet.</div>}
        </section>
        {off.length > 0 && <section aria-labelledby="rec-off" className="d-flex flex-column gap-2">
          <h2 id="rec-off" className="fs-6 mb-0">Not accepted or cancelled</h2>
          {off.map((o) => <OrderRow key={o.order_id} o={o} />)}
        </section>}
      </>}
      {note}
    </CustomerPage>
  )
}
