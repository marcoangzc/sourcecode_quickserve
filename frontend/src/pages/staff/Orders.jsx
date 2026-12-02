// Board: staff → orders (Pending to confirm, New order arrives, Insufficient stock, Edit items,
// Cancel a confirmed order, Order cancelled stock restored, Already served, Reject). FR-OR-02..04.
import { useState } from 'react'
import { get, post, put } from '../../api/client'
import { ActBtn, Alert, Badge, Btn, Field, IconBtn, Kv, Modal, Reward, Step, Tabs, Upd, rm, useToast } from '../../components/lib'
import { fmtAgo, fmtDur, fmtTime } from '../../components/format'
import { bill } from '../../components/billcalc'
import { useLoad, usePolling } from '../../components/usePolling'
import { CounterBanner, StaffPage, useFrame, useStaffData } from '../../layout/frames'

const PAY = { Online: 'Pays online', Cash: 'Pays at counter' }
const REJECT = ['Duplicate order', 'Prank or test order', 'Kitchen is closing', 'Other']
const CANCEL = ['Customer changed mind', 'Wrong order', 'Out of stock', 'Other']
const ago = (m) => fmtAgo(m)

const Line = ({ l }) => (
  <div><span className="fw-semibold me-2">{l.quantity} ×</span>{l.name}{l.is_reward && <> <Reward /></>}
    {l.note && <div className="small text-body-secondary">Note: {l.note}</div>}</div>
)

function PendingCard({ o, err, onReject, onEdit, onConfirm }) {
  return (
    <div className="card"><div className="card-body d-flex flex-column gap-2 p-3">
      <div className="d-flex align-items-center gap-2"><span className="fs-4 fw-bold lh-1">{o.table_label}</span>
        <span className="flex-grow-1 small text-body-secondary">#{o.order_id} · {ago(o.minutes)}</span><Badge tone="outline">{PAY[o.payment_method]}</Badge></div>
      {err && <Alert tone="danger" title={err.message} text={err.hint} />}
      <div className="d-flex flex-column gap-1">{o.lines.map((l) => <Line key={l.item_id} l={l} />)}</div>
      <Kv a="Total incl. service charge and SST" b={rm(o.total)} cls="small fw-semibold" />
      <div className="d-flex gap-2"><Btn kind="outline-danger" c="flex-fill" onClick={onReject}>Reject</Btn>
        <Btn kind={err ? 'primary' : 'outline-secondary'} c="flex-fill" onClick={onEdit}>Edit</Btn>
        <Btn c="flex-fill" i="check-lg" dis={!!err} onClick={onConfirm}>Confirm</Btn></div>
    </div></div>
  )
}

function ConfCard({ o, onCancel }) {
  const served = o.status === 'Served'
  const since = o.confirmed_at ? Math.max(0, Math.floor((Date.now() - new Date(o.confirmed_at)) / 60000)) : o.minutes
  return (
    <div className="card"><div className="card-body d-flex flex-column gap-2 p-3">
      <div className="d-flex align-items-center gap-2"><span className="fs-4 fw-bold lh-1">{o.table_label}</span>
        <span className="flex-grow-1 small text-body-secondary">#{o.order_id}</span>
        <Badge tone={served ? 'brand' : 'wait'}>{served ? `Served ${fmtTime(o.served_at)}` : `In the kitchen ${fmtDur(since)}`}</Badge></div>
      <div className="d-flex flex-column gap-1">{o.lines.map((l) => <Line key={l.item_id} l={l} />)}</div>
      {!served && <div className="d-flex gap-2"><Btn kind="outline-danger" c="flex-fill" onClick={onCancel}>Cancel order</Btn></div>}
    </div></div>
  )
}

function EditSheet({ o, onClose, onSaved }) {
  const menu = useLoad(() => get('/api/menu-items'))
  const [lines, setLines] = useState(o.lines.map((l) => ({ item_id: l.item_id, name: l.name, quantity: l.quantity, price: Number(l.unit_price) })))
  const [adding, setAdding] = useState(false)
  const [err, setErr] = useState(null)
  const setQ = (id, q) => setLines((ls) => ls.map((l) => (l.item_id === id ? { ...l, quantity: q } : l)))
  const add = (id) => {
    const m = (menu.data || []).find((x) => String(x.item_id) === id)
    if (m && !lines.some((l) => l.item_id === m.item_id)) setLines((ls) => [...ls, { item_id: m.item_id, name: m.name, quantity: 1, price: Number(m.price) }])
    setAdding(false)
  }
  const sub = lines.reduce((a, l) => a + l.price * l.quantity, 0)
  // the new total is worked out like the order's own (service charge, then SST on both), with the
  // restaurant's rates from the table bill, not by scaling the old total (N3, QA run 2026-11-26)
  const rates = useLoad(() => get(`/api/tables/${o.table_id}/bill`), [o.table_id])
  const newTotal = rates.data ? bill(sub, rates.data.service_charge_rate, rates.data.sst_rate).bill_total : null
  const save = async () => {
    try { await put(`/api/orders/${o.order_id}/items`, { items: lines.map((l) => ({ item_id: l.item_id, quantity: l.quantity })) }); onSaved() }
    catch (e) { setErr(e.fields?.items || e.message) }
  }
  return (
    <Modal title={`Edit order #${o.order_id} · ${o.table_label}`} sheet onClose={onClose}
      foot={<><Btn kind="outline-secondary" onClick={onClose}>Cancel</Btn><Btn onClick={save} dis={!lines.length}>Save changes</Btn></>}>
      {err && <div className="invalid-feedback d-block">{err}</div>}
      {lines.map((l) => (
        <div key={l.item_id} className="d-flex align-items-center gap-2"><span className="flex-grow-1 fw-medium">{l.name}</span>
          <Step q={l.quantity} min={l.quantity <= 1} max={l.quantity >= 20} label={`Quantity of ${l.name}`}
            onDec={() => setQ(l.item_id, l.quantity - 1)} onInc={() => setQ(l.item_id, l.quantity + 1)} />
          <IconBtn icon="trash" label={`Remove ${l.name}`} onClick={() => setLines((ls) => ls.filter((x) => x.item_id !== l.item_id))} /></div>
      ))}
      {adding ? <Field value="" onChange={add} sel aria="Add a dish" options={[{ value: '', label: 'Choose a dish…', disabled: true },
        ...(menu.data || []).filter((m) => m.is_available && !lines.some((l) => l.item_id === m.item_id)).map((m) => ({ value: String(m.item_id), label: `${m.name} · ${rm(m.price)}` }))]} />
        : <Btn kind="outline-primary" i="plus-lg" block onClick={() => setAdding(true)}>Add a dish</Btn>}
      <Kv a="New total" b={newTotal === null ? '…' : rm(newTotal)} cls="fs-5 fw-semibold" />
    </Modal>
  )
}

function RejectSheet({ o, onClose, onDone }) {
  const [reason, setReason] = useState(REJECT[0])
  const [note, setNote] = useState('')
  const [err, setErr] = useState(null)
  const go = async () => {
    const full = note.trim() ? `${reason}: ${note.trim()}`.slice(0, 100) : reason
    setErr(null)
    try { await post(`/api/orders/${o.order_id}/reject`, { reason: full }); onDone() } catch (e) { setErr(e) }   // was unhandled (#65)
  }
  return (
    <Modal title={`Reject order #${o.order_id} · ${o.table_label}?`} sheet onClose={onClose}
      foot={<><Btn kind="outline-secondary" onClick={onClose}>Keep order</Btn><ActBtn kind="danger" busy="Rejecting…" onClick={go}>Reject order</ActBtn></>}>
      {err && <Alert tone="danger" title={err.message} text={err.hint} />}
      <Field label="Reason shown to the customer" value={reason} onChange={setReason} sel options={REJECT.map((r) => ({ value: r, label: r }))} />
      <Field label="Note (optional)" value={note} onChange={setNote} ph="Add a note" maxLength={60} />
      <div className="small text-body-secondary">Kept on record. No stock deducted.</div>
    </Modal>
  )
}

function CancelSheet({ o, onClose, onDone, onBlocked }) {
  const [reason, setReason] = useState(CANCEL[0])
  const go = async () => {
    try { onDone(await post(`/api/orders/${o.order_id}/cancel`, { reason })) } catch (e) { onBlocked(e) }
  }
  return (
    <Modal title={`Cancel order #${o.order_id}?`} sheet onClose={onClose}
      foot={<><Btn kind="outline-secondary" onClick={onClose}>Keep order</Btn><ActBtn kind="danger" busy="Cancelling…" onClick={go}>Cancel order</ActBtn></>}>
      <fieldset><legend className="form-label">Reason</legend><div className="qs-chipset">
        {CANCEL.map((r) => <button key={r} type="button" className={`qs-chip${r === reason ? ' on' : ''}`} aria-pressed={r === reason} onClick={() => setReason(r)}>{r}</button>)}
      </div></fieldset>
      <div className="small text-body-secondary"><i className="bi bi-arrow-counterclockwise" aria-hidden="true" /> Stock goes back automatically.</div>
    </Modal>
  )
}

export default function Orders() {
  const [tab, setTab] = useState(0)
  const status = ['Pending', 'Confirmed', 'Served'][tab]
  const { data, refresh } = usePolling(() => get('/api/orders', { status }), [status])
  const { refreshLow, markSeen } = useStaffData()
  const frame = useFrame()
  const [toast, show] = useToast()                // "Confirmed #204 · T12" after an action (#33)
  const [errs, setErrs] = useState({})           // order_id -> insufficient stock error
  const [sheet, setSheet] = useState(null)
  const [done, setDone] = useState(null)         // cancelled message
  const close = () => setSheet(null)
  const confirm = async (o) => {
    try {
      await post(`/api/orders/${o.order_id}/confirm`); setErrs((e) => ({ ...e, [o.order_id]: undefined })); refreshLow()
      markSeen([o.order_id]); show(`Confirmed #${o.order_id} · ${o.table_label}`)
    }
    catch (e) {
      // another cashier already confirmed or rejected it: the card leaves the list on refresh, so say why (QA 4.2 TC-OR-03)
      if (e.status === 409 && / is already /.test(e.message)) show(e.message, { icon: 'x-circle-fill' })
      else setErrs((x) => ({ ...x, [o.order_id]: e }))
    }
    refresh()
  }
  const p = data?.pending_count || 0
  const c = data?.confirmed_count || 0
  const labels = [<>Pending {p > 0 && <span className="badge qs-b-wait-solid ms-2">{p}</span>}</>,
    <>Confirmed {c > 0 && <span className="badge qs-b-neutral ms-2">{c}</span>}</>, 'Served']
  const sheets = {
    edit: () => <EditSheet o={sheet.o} onClose={close} onSaved={() => { close(); setErrs((e) => ({ ...e, [sheet.o.order_id]: undefined })); markSeen([sheet.o.order_id]); show(`Updated #${sheet.o.order_id} · ${sheet.o.table_label}`); refresh() }} />,
    reject: () => <RejectSheet o={sheet.o} onClose={close} onDone={() => { close(); markSeen([sheet.o.order_id]); show(`Rejected #${sheet.o.order_id} · ${sheet.o.table_label}`, { icon: 'x-circle-fill' }); refresh() }} />,
    cancel: () => <CancelSheet o={sheet.o} onClose={close} onBlocked={(e) => setSheet({ kind: 'blocked', o: sheet.o, e })}
      onDone={(r) => { close(); setDone(r); refresh(); refreshLow() }} />,
    blocked: () => (
      <Modal title={`Can't cancel #${sheet.o.order_id}`} onClose={close} foot={<Btn onClick={close}>Close</Btn>}>
        <div><Alert tone="danger" title={sheet.e.message} text={sheet.e.hint} /></div></Modal>),
  }
  const restored = done && (done.restored.length
    ? `Stock restored: ${done.restored[0].name} +${done.restored[0].quantity}${done.restored.length > 1 ? ` and ${done.restored.length - 1} more` : ''}.` : 'No stock to restore.')
  return (
    <StaffPage title="Orders" tab="Orders" act="Orders" modal={sheet && sheets[sheet.kind]()}>
      <CounterBanner requests={data?.counter_requests} />   {/* §12, from the same poll as the orders */}
      {done && tab === 1 && <Alert tone="primary" icon="arrow-counterclockwise" title={done.message} text={restored} />}
      <div className="d-flex justify-content-between align-items-center"><Tabs labels={labels} active={tab} onChange={(t) => { setTab(t); setDone(null) }} /></div>
      <Upd />
      {data && data.orders.length === 0 && <div className="card"><div className="qs-emp"><div className="fw-semibold fs-6">
        {['No orders waiting to confirm', 'Nothing in the kitchen', 'No served orders yet'][tab]}</div></div></div>}
      {data && data.orders.map((o) => (tab === 0
        ? <PendingCard key={o.order_id} o={o} err={errs[o.order_id]} onConfirm={() => confirm(o)}
          onEdit={() => setSheet({ kind: 'edit', o })} onReject={() => setSheet({ kind: 'reject', o })} />
        : <ConfCard key={o.order_id} o={o} onCancel={() => setSheet({ kind: 'cancel', o })} />))}
      {toast(frame === 'ph')}
    </StaffPage>
  )
}
