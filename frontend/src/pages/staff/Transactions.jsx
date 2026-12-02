// Board: staff → void-approval (Supervisor prompt, Approval failed, Voided record). FR-PY-04.
// The cashier's list of today's payments is not drawn on the board; it reuses the qs-list rows.
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { get, post } from '../../api/client'
import { Alert, Badge, Btn, Field, I, Kv, Modal, Reward, Upd, rm } from '../../components/lib'
import { fmtTime } from '../../components/format'
import { useLoad, usePolling } from '../../components/usePolling'
import { StaffPage } from '../../layout/frames'
import { roundingText } from '../customer/Cart'

const day = (iso) => new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'Asia/Kuala_Lumpur' }).replace('Sept', 'Sep')

// Online payments the gateway took but we could not record (issue #7, API.md §10): staff refund or settle
// them, then write down what they did. Shown above today's list only when there is something to show.
const NEED = 'Say what you did, for example "Refunded online".'
const today = () => day(new Date().toISOString())
const when = (iso) => (iso ? (day(iso) === today() ? fmtTime(iso) : `${day(iso)}, ${fmtTime(iso)}`) : '')
const gatewayName = (g) => ({ billplz: 'Billplz', stripe: 'Stripe', sandbox: 'the test gateway' }[g] || 'the payment gateway')
// D61: these gateways refund through their API, so staff can send the money back from here
const canRefund = (g) => g === 'stripe' || g === 'sandbox'

function ResolveForm({ c, onClose, onDone }) {
  const [text, setText] = useState('')
  const [err, setErr] = useState(null)          // 400: under the field
  const [conflict, setConflict] = useState(null) // 409 / other: alert
  const [busy, setBusy] = useState(false)
  const refund = async () => {
    setBusy(true); setErr(null); setConflict(null)
    try { await post(`/api/payments/review/${c.ref}/refund`); onDone() }
    catch (e) { setConflict(e); setBusy(false) }
  }
  const go = async () => {
    if (!text.trim()) { setErr(NEED); return }
    setBusy(true); setErr(null); setConflict(null)
    try { await post(`/api/payments/review/${c.ref}/resolve`, { resolution: text.trim() }); onDone() }
    catch (e) { if (e.fields?.resolution) setErr(e.fields.resolution); else setConflict(e); setBusy(false) }
  }
  return (
    <Modal title={`Sort out ${rm(c.amount)} · ${c.table_label}`} sheet onClose={onClose}
      foot={<><Btn kind="outline-secondary" onClick={onClose}>Cancel</Btn>
        {conflict?.status === 409 ? <Btn onClick={onDone}>Close and refresh</Btn> : <Btn dis={busy} onClick={go}>Mark sorted out</Btn>}</>}>
      {conflict && <Alert tone="danger" title={conflict.message} />}
      <Alert tone="warning" title="Paid online but not added to a bill" text={c.note} />
      <div className="card"><div className="card-body d-flex flex-column gap-1 small">
        <Kv a="Reference" b={<span className="font-monospace fw-semibold">{c.ref}</span>} />
        <Kv a="Amount" b={<span className="fw-semibold">{rm(c.amount)}</span>} />
        <Kv a="Table" b={c.table_label} /><Kv a="Paid with" b={c.paid_with || c.method_text} /><Kv a="Paid at" b={when(c.at)} /></div></div>
      {canRefund(c.gateway) ? <>
        <Btn kind="danger" i="arrow-counterclockwise" dis={busy || conflict?.status === 409} onClick={refund}>Refund {rm(c.amount)} through {gatewayName(c.gateway)}</Btn>
        <div className="small text-body-secondary">The whole amount goes back to the customer's {c.method_text.toLowerCase()} and the payment is marked sorted out. Settled it another way? Say what you did below.</div></>
        : <div className="small">Refund it in {gatewayName(c.gateway)}'s dashboard (reference <span className="font-monospace fw-semibold">{c.ref}</span>), or settle it another way, then say what you did.</div>}
      <Field label="What did you do?" value={text} onChange={(v) => { setText(v); setErr(null) }} err={err} maxLength={200}
        ph={`Refunded ${rm(c.amount)} in ${gatewayName(c.gateway)}`} help={err ? '' : 'Shown to staff in the list below. Up to 200 characters.'} />
    </Modal>
  )
}

function ToCheck({ data, error, onOpen }) {
  if (error && !data) return <Alert tone="danger" title="Could not load online payments to check" text={error.message} />
  if (!data || (data.open.length === 0 && data.resolved.length === 0)) return null
  return (
    <section aria-labelledby="to-check" className="d-flex flex-column gap-2">
      <h2 id="to-check" className="fs-6 mb-0 d-flex align-items-center gap-2">Online payments to check
        {data.open.length > 0 && <Badge tone="danger-solid">{data.open.length}</Badge>}</h2>
      {data.open.length > 0 && <div className="small text-body-secondary">The customer paid online but it could not be added to a bill. Refund it or settle it, then mark it sorted out.</div>}
      {data.open.length > 0 && <div className="qs-list">
        {data.open.map((c) => (
          <button key={c.ref} type="button" onClick={() => onOpen(c)}>
            <I n="exclamation-triangle-fill" c="text-danger" />
            <span className="flex-grow-1 min-w-0"><span className="d-block fw-semibold">{c.table_label} · {c.paid_with || c.method_text} · Ref <span className="font-monospace">{c.ref}</span></span>
              <span className="d-block small text-body-secondary">{when(c.at)} · {c.note}</span></span>
            <span className="fw-bold">{rm(c.amount)}</span><I n="chevron-right" /></button>))}
      </div>}
      {data.open.length === 0 && <div className="small text-body-secondary"><I n="check-circle-fill" c="text-primary" /> Nothing to check right now.</div>}
      {data.resolved.length > 0 && <>
        <h3 className="fs-6 mb-0 mt-1 text-body-secondary">Sorted out, last 7 days</h3>
        <div className="qs-list">
          {data.resolved.map((c) => (
            <div key={c.ref}><I n="check-circle-fill" c="text-primary" />
              <span className="flex-grow-1 min-w-0"><span className="d-block fw-semibold">{c.table_label} · Ref <span className="font-monospace">{c.ref}</span></span>
                <span className="d-block small">{c.resolution}</span>
                <span className="d-block small text-body-secondary">{c.resolved_by}, {when(c.resolved_at)}</span></span>
              <span className="text-body-secondary">{rm(c.amount)}</span></div>))}
        </div></>}
    </section>
  )
}

export function TodayList() {
  const { data } = usePolling(() => get('/api/transactions/today'))
  const review = usePolling(() => get('/api/payments/review'), [], { interval: 10000 })
  const [open, setOpen] = useState(null)
  return (
    <StaffPage title="Transactions" tab="Pay" act="Payments"
      modal={open && <ResolveForm c={open} onClose={() => setOpen(null)} onDone={() => { setOpen(null); review.refresh() }} />}>
      <ToCheck data={review.data} error={review.error} onOpen={setOpen} />
      <div className="d-flex justify-content-between align-items-center"><div className="fw-medium">Today</div><Upd /></div>
      <div className="qs-list">
        {(data || []).map((t) => (
          <Link key={t.txn_id} to={`/pay/tx/${t.txn_id}`}><span className="flex-grow-1 min-w-0"><span className="d-block fw-semibold">{t.receipt_no}</span>
            <span className="d-block small text-body-secondary">{fmtTime(t.paid_at)} · Table {t.table_label} · {t.method_text}</span></span>
            {/* a voided row is not only struck through: it says so, also to screen readers (#57) */}
            {t.status !== 'Paid' && <Badge tone="neutral">{t.status === 'Refunded' && Number(t.refund_amount) < Number(t.total) ? `Refunded ${rm(t.refund_amount)}` : t.status}</Badge>}
            <span className={t.status === 'Voided' ? 'text-decoration-line-through text-secondary' : 'fw-bold'}>{rm(t.total)}</span><I n="chevron-right" /></Link>))}
        {data && data.length === 0 && <div className="text-body-secondary">No payments yet today.</div>}
      </div>
    </StaffPage>
  )
}

function VoidForm({ t, onClose, onDone }) {
  const [reason, setReason] = useState('')
  const [id, setId] = useState('')
  const [pw, setPw] = useState('')
  const [failed, setFailed] = useState(null)
  const [errs, setErrs] = useState({})
  const [blocked, setBlocked] = useState(null)          // 409 etc.: a page alert with the server's hint (#47)
  const [busy, setBusy] = useState(false)
  const go = async () => {
    setErrs({}); setFailed(null); setBlocked(null); setBusy(true)          // no stale messages from the last try (#47)
    try { onDone(await post(`/api/transactions/${t.txn_id}/void`, { reason, owner_login_id: id, owner_password: pw })) }
    catch (e) {
      setPw('')
      if (e.status === 403) setFailed(e)
      else if (e.fields && Object.keys(e.fields).length) setErrs(e.fields)
      else setBlocked(e)                                  // e.g. 409 already voided / refunded (#15, #47)
    } finally { setBusy(false) }
  }
  return (
    <Modal title={`Void ${t.receipt_no}`} sheet onClose={onClose} foot={<><Btn kind="outline-secondary" onClick={onClose}>Cancel</Btn><Btn kind="danger" dis={busy} onClick={go}>Approve void</Btn></>}>
      {failed && <Alert tone="danger" title="Owner ID or password is incorrect" text="The transaction was not voided. Try again." />}
      {blocked && <Alert tone="danger" title={blocked.message} text={blocked.hint} />}
      <Field label="Reason for the void" value={reason} onChange={setReason} err={errs.reason} maxLength={100} />
      {/* D56 (API.md §15): a void means the payment was recorded wrongly; the orders go back on the bill */}
      <div className="alert alert-secondary small mb-0">
        <div>The orders go back on {t.table_label}'s bill. Charge the table again, or cancel the orders.</div>
        {ONLINE(t) && <div className="mt-1">The {rm(t.total)} paid online goes back to the customer through the payment gateway.</div>}
        {t.points_earned > 0 && <div className="mt-1">{t.points_earned} points earned on this bill will be taken back.</div>}
        {/* D57: a membership joined in this payment is undone with it, unless it has been used since */}
        {t.member_joined && <div className="mt-1">{t.member?.name || 'The customer'} joined as a member in this payment. The membership is undone too, unless it has been used since.</div>}</div>
      <div><div className="fw-semibold">Supervisor approval</div><div className="small text-body-secondary">Owner enters their ID and password.</div></div>
      <Field label="Owner ID" value={id} onChange={setId} autoCapitalize="none" autoComplete="off" />
      <Field value={pw} onChange={setPw} type="password" aria="Owner password" ph="Owner password" autoComplete="off" />
    </Modal>
  )
}

// paid through the payment gateway: an online method recorded without a cashier
const ONLINE = (t) => ['Card', 'EWallet', 'OnlineBanking'].includes(t.method) && !t.staff
const ids = (xs) => xs.map((x) => `#${x}`).join(', ')

// D56: after a void the orders are back on the table's bill – say so and lead to charging it again
function VoidedNext({ r }) {
  const nav = useNavigate()
  const b = r.restored
  return (
    <div className="alert alert-primary d-flex flex-column gap-2 mb-0" role="status">
      <div className="fw-semibold"><I n="check-circle-fill" /> {b && b.orders.length
        ? `Voided. ${b.orders.length === 1 ? 'Order' : 'Orders'} ${ids(b.orders)} ${b.orders.length === 1 ? 'is' : 'are'} back on ${b.label}'s bill.`
        : 'Voided.'}</div>
      {r.points_reversed > 0 && <div className="small">{r.points_reversed} points taken back from {r.member?.name || 'the member'}.</div>}
      {r.membership && <div className="small">{r.membership.undone
        ? `${r.membership.name}'s membership is undone. They can join again when you charge the table.`
        : `${r.membership.name} stays a member (the membership has been used since).`}</div>}
      {b && b.other_unpaid_orders?.length > 0 && <Alert tone="warning"
        title={`${b.label} already has new orders (${ids(b.other_unpaid_orders)}).`}
        text="They are on the same bill now — check with the customers before charging." />}
      {r.gateway_refund ? <div className="small">{r.gateway_refund.status === 'manual' ? <I n="exclamation-triangle-fill" c="text-warning" /> : <I n="arrow-counterclockwise" />} {r.gateway_refund.message}</div>
        : r.online && <div className="small">The money is still with the payment gateway. Refund it in its dashboard if the customer is not charged again.</div>}
      {b && <div className="d-flex flex-wrap gap-2">
        <Btn i="cash" onClick={() => nav(`/pay?table=${b.table_id}`)}>Take payment for {b.label}</Btn>
        <Btn kind="outline-secondary" onClick={() => nav('/orders')}>Open orders</Btn></div>}
    </div>
  )
}

export default function TransactionDetail() {
  const { id } = useParams()
  const { data: t, error, setData } = useLoad(() => get(`/api/transactions/${id}`), [id])
  const [sheet, setSheet] = useState(false)
  const [after, setAfter] = useState(null)          // the void's answer: restored orders, points taken back (D56)
  const voided = t?.status === 'Voided'
  // a refunded (even partly) transaction can't be voided (#6, #47)
  const canVoid = t?.status === 'Paid' && !(Number(t?.refund_amount) > 0)
  return (
    <StaffPage title="Transactions" tab="Pay" act="Payments" modal={sheet && t && <VoidForm t={t} onClose={() => setSheet(false)} onDone={(r) => { setSheet(false); setAfter({ ...r, member: t.member, online: ONLINE(t) }); setData(r.transaction) }} />}>
      {after && <VoidedNext r={after} />}
      <div className="d-flex justify-content-between align-items-center"><Link to="/pay/transactions" className="small"><I n="chevron-left" /> Transactions</Link><Upd /></div>
      {error && <Alert tone="danger" title={error.message} />}
      {t && <>
        <div className="card"><div className="card-body d-flex flex-column gap-2 p-3">
          <div className="d-flex justify-content-between align-items-center"><h2 className="fs-5">{t.receipt_no}</h2>
            {voided ? <Badge tone="neutral">Voided</Badge> : <Badge tone="brand">{t.status}</Badge>}</div>
          <div className="small text-body-secondary">{day(t.paid_at)}, {fmtTime(t.paid_at)} · Table {t.table_label} · {t.method_text}{t.staff ? ` · ${t.staff}` : ''}</div>
          <div className="d-flex flex-column gap-1 small">
            {t.lines.map((l) => <Kv key={`${l.item_id}-${l.is_reward}`} a={l.is_reward ? <>{l.quantity} × {l.name} <Reward price={false} /></> : `${l.quantity} × ${l.name}`} b={rm(l.line_total)} />)}
            <hr className="my-1" /><Kv a="Subtotal" b={rm(t.subtotal)} />
            {Number(t.discount) > 0 && <Kv a={`Voucher ${t.voucher_code}`} b={`−${rm(t.discount)}`} />}
            <Kv a={`Service charge (${Number(t.service_charge_rate)}%)`} b={rm(t.service_charge)} /><Kv a={`SST (${Number(t.sst_rate)}%)`} b={rm(t.sst)} /></div>
          {t.bill_total !== undefined && <Kv a="Total" b={rm(t.bill_total)} cls="fw-semibold" />}
          {t.bill_total !== undefined && Number(t.rounding) !== 0 && <Kv a="Rounding adj." b={roundingText(t.rounding)} cls="small" />}
          <Kv a={t.bill_total !== undefined ? 'Amount to pay' : 'Total'} b={<span className={voided ? 'text-decoration-line-through text-secondary' : ''}>{rm(t.total)}</span>} cls="fs-5 fw-semibold" />
        </div></div>
        {voided ? <>
          <div className="alert alert-secondary mb-0"><span className="qs-ai"><I n="slash-circle" /></span><div className="flex-grow-1">
            <div className="fw-semibold">Voided on {day(t.voided_at)}, {fmtTime(t.voided_at)}</div>
            <div className="small"><Kv a="Requested by" b={`${t.void_requested_by} (${t.void_requested_role})`} /><Kv a="Approved by" b={`${t.voided_by} (Owner)`} /><Kv a="Reason" b={t.reason} /></div></div></div>
          <div className="small text-body-secondary">Kept in history and reports.</div></>
          : canVoid ? <Btn kind="outline-danger" block onClick={() => setSheet(true)}>Void this transaction</Btn>
            : <div className="small text-body-secondary"><I n="info-circle" /> {Number(t.refund_amount) > 0
              ? `Refunded ${rm(t.refund_amount)}, so it can't be voided.${Number(t.refund_amount) < Number(t.total) ? ' Refund the rest in Transactions instead.' : ''}`
              : `This transaction is ${t.status.toLowerCase()}, so it can't be voided.`}</div>}
      </>}
    </StaffPage>
  )
}
