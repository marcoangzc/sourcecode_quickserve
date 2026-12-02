// Board: staff → home (cashier phone: Busy day, Quiet morning, Low-stock warning,
// Choose dishes to mark unavailable) and owner → owner-home (Owner). FR-SH-04.
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { get, put } from '../../api/client'
import { useAuth } from '../../auth/AuthContext'
import { Badge, Btn, I, Kv, Modal, Tbl, Tile, Toggle, Upd, rm } from '../../components/lib'
import { fmtAgo, fmtDay, fmtDur, fmtQty } from '../../components/format'
import { usePolling } from '../../components/usePolling'
import { CounterBanner, StaffPage, useFrame, useStaffData } from '../../layout/frames'

const R = { c: 'text-end' }

function attention(d, toCheck = 0) {
  const a = []
  // online payments the gateway took but we could not record (API.md §10) – most urgent, money is involved
  if (toCheck) a.push({ icon: 'credit-card', text: `${toCheck} online ${toCheck === 1 ? 'payment' : 'payments'} to check`, where: 'Payments', action: 'Check', pcAction: 'Open', to: '/pay/transactions' })
  if (d.pending_orders) a.push({ icon: 'journal-text', text: `${d.pending_orders} ${d.pending_orders === 1 ? 'order' : 'orders'} waiting to confirm`, where: 'Orders', action: 'Review', to: '/orders' })
  d.waiter_calls.forEach((w) => a.push({ icon: 'bell', text: `${w.label} is calling a waiter`, where: 'Tables', action: 'Open', to: '/tables' }))
  d.called_tickets.forEach((t) => a.push({ icon: 'people', text: `${t.ticket_no} called ${fmtAgo(t.minutes_ago)}`, where: 'Queue', action: 'Queue', pcAction: 'Open', to: '/queue' }))
  return a
}

const subs = (d) => ({
  // #36: the big number counts today's orders; the line under it says what is open right now (may include earlier days)
  orders: d.pending_orders || d.kitchen_orders ? `Now: ${d.pending_orders} to confirm · ${d.kitchen_orders} in the kitchen` : d.orders_today ? 'All confirmed and served' : 'No orders yet today',
  tables: d.open_tables ? `${d.awaiting_payment} awaiting payment` : 'All tables free',
  queue: d.queue_waiting ? `Longest wait ${fmtDur(d.longest_wait_min)}` : 'No one waiting',
  low: d.low_stock ? d.low_stock_items.map((x) => x.name).join(', ') : 'All ingredients above minimum',
})

// ---------------------------------------------------------------- Mark dishes unavailable (sheet)
function UnavailSheet({ dishes, onClose, onSaved }) {
  const [off, setOff] = useState(() => Object.fromEntries(dishes.map((d) => [d.item_id, !d.is_available])))
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  const save = async () => {
    setBusy(true); setErr(null)
    try {
      await put('/api/menu-items/availability', { items: dishes.map((d) => ({ item_id: d.item_id, is_available: !off[d.item_id] })) })
      onSaved()
    } catch (e) { setErr(e.message) } finally { setBusy(false) }
  }
  return (
    <Modal title="Mark dishes unavailable" sheet onClose={onClose}
      foot={<><Btn kind="outline-secondary" onClick={onClose}>Cancel</Btn><Btn onClick={save} dis={busy}>Save</Btn></>}>
      <div className="small text-body-secondary">Switch on to mark unavailable.</div>
      {err && <div className="invalid-feedback d-block">{err}</div>}
      <div className="d-flex flex-column">
        {dishes.map((d) => (
          <div key={d.item_id} className="d-flex align-items-center gap-3 py-2">
            <div className="flex-grow-1 min-w-0"><div className="fw-semibold">{d.name}</div>
              <div className="small text-body-secondary">{d.plates_left === null ? '' : `About ${d.plates_left} ${d.plates_left === 1 ? 'plate' : 'plates'} left`}</div></div>
            <Toggle label={`Mark ${d.name} unavailable`} on={off[d.item_id]} onChange={(v) => setOff((s) => ({ ...s, [d.item_id]: v }))} />
          </div>
        ))}
      </div>
    </Modal>
  )
}

// ---------------------------------------------------------------- cashier phone
function PhoneHome({ d, toCheck, onChanged }) {
  const { staff } = useAuth()
  const { perms } = useStaffData()
  const [sheet, setSheet] = useState(false)
  const s = subs(d)
  const todo = attention(d, toCheck)
  const canMark = staff.role === 'Owner' || perms?.cashier_unavailable
  const hit = d.affected_dishes.length > 0
  const row = (icon, label, num, sub, to, tone) => (
    <Link to={to}><Tile icon={icon} tone={tone === 'danger-solid' ? 'red' : ''} />
      <span className="flex-grow-1"><span className="d-block fw-semibold">{label}</span>{sub && <span className="d-block small text-body-secondary">{sub}</span>}</span>
      {tone ? <Badge tone={tone}>{num}</Badge> : <span className="num">{num}</span>}<I n="chevron-right" /></Link>
  )
  return (
    <StaffPage title="Home" tab="Home"
      modal={sheet && <UnavailSheet dishes={d.affected_dishes} onClose={() => setSheet(false)} onSaved={() => { setSheet(false); onChanged() }} />}>
      <div className="d-flex justify-content-between align-items-center">
        <div className="small text-body-secondary">{fmtDay()} · {staff.name}, {staff.role}</div><Upd /></div>
      <CounterBanner requests={d.counter_requests} />
      {/* #36: red only when low stock stops dishes; otherwise a yellow reminder to reorder */}
      {d.low_stock > 0 && (
        <div className={`alert ${hit ? 'alert-danger' : 'alert-warning'} d-flex flex-column gap-2 mb-0`} role={hit ? 'alert' : 'status'}>
          <div className="d-flex align-items-center gap-2 fw-semibold"><span className="qs-ai"><I n="exclamation-triangle-fill" /></span>
            {d.low_stock} {d.low_stock === 1 ? 'ingredient is' : 'ingredients are'} low</div>
          <div className="small">{d.low_stock_items.map((x) => (
            <Kv key={x.ingredient_id} a={x.name} b={`${fmtQty(x.current_stock, x.unit)} left · minimum ${fmtQty(x.min_level, x.unit)}`} />))}</div>
          <div className="small">{hit ? `Affects ${d.affected_dishes.length} ${d.affected_dishes.length === 1 ? 'dish' : 'dishes'}.` : 'No dishes are affected yet. Reorder soon.'}</div>
          {canMark && hit && <Btn kind="danger" block onClick={() => setSheet(true)}>Mark dishes unavailable</Btn>}
        </div>
      )}
      {(d.low_stock === 0 || todo.length > 0) && (
        <section><h2 className="fs-6 mb-2">Needs attention</h2><div className="qs-list">
          {todo.length === 0
            ? <div className="text-body-secondary"><Tile icon="check-lg" tone="gray" />Nothing needs you right now.</div>
            : todo.map((t, k) => (
              <div key={k}><Tile icon={t.icon} tone="wait" /><span className="flex-grow-1 fw-semibold">{t.text}</span>
                <Link to={t.to} className="btn btn-outline-primary btn-sm">{t.action}</Link></div>))}
        </div></section>
      )}
      <section><h2 className="fs-6 mb-2">Today</h2><div className="qs-list">
        {row('journal-text', 'Orders today', d.orders_today, s.orders, '/orders')}
        {row('table', 'Open tables', `${d.open_tables} of ${d.tables_total}`, s.tables, '/tables')}
        {row('people', 'Queue', d.queue_waiting, s.queue, '/queue')}
        {row('box-seam', 'Low stock', d.low_stock, s.low, staff.role === 'Owner' ? '/owner/inventory' : '/home', d.low_stock ? (hit ? 'danger-solid' : 'wait') : '')}
      </div></section>
    </StaffPage>
  )
}

// ---------------------------------------------------------------- owner PC
function Stat({ icon, label, value, sub }) {
  return <div className="qs-stat"><Tile icon={icon} size="lg" /><div className="min-w-0"><span>{label}</span><b>{value}</b><span>{sub}</span></div></div>
}

const and = (xs) => (xs.length <= 1 ? xs.join('') : `${xs.slice(0, -1).join(', ')} and ${xs[xs.length - 1]}`)

function OwnerHome({ d, toCheck }) {
  const s = subs(d)
  const todo = attention(d, toCheck)
  const sales = d.sales
  const hit = d.affected_dishes?.length > 0
  return (
    <StaffPage title="Home" act="Home" sub={fmtDay()}>
      <CounterBanner requests={d.counter_requests} />
      {d.low_stock > 0 && (
        <div className={`alert ${hit ? 'alert-danger' : 'alert-warning'} d-flex align-items-center gap-3 mb-0`} role={hit ? 'alert' : 'status'}><I n="exclamation-triangle-fill" />
          <div className="flex-grow-1"><span className="fw-semibold">{d.low_stock} {d.low_stock === 1 ? 'ingredient is' : 'ingredients are'} below {d.low_stock === 1 ? 'its' : 'their'} minimum:</span>{' '}
            {and(d.low_stock_items.map((x) => `${x.name} (${fmtQty(x.current_stock, x.unit)}, minimum ${fmtQty(x.min_level, x.unit)})`))}.
            {!hit && ' No dishes are affected yet.'}</div>
          <Link to="/owner/inventory" className={`btn ${hit ? 'btn-danger' : 'btn-outline-dark'} btn-sm`}>Open inventory</Link></div>
      )}
      <div className="d-flex gap-3">
        <Stat icon="clipboard2-check" label="Orders today" value={d.orders_today} sub={s.orders} />
        <Stat icon="grid-3x3-gap" label="Open tables" value={`${d.open_tables} of ${d.tables_total}`} sub={s.tables} />
        <Stat icon="people" label="Queue" value={d.queue_waiting} sub={s.queue} />
        <Stat icon="wallet2" label="Sales today" value={rm(sales.revenue)} sub={`${sales.bills} paid ${sales.bills === 1 ? 'bill' : 'bills'} · ${sales.voids} ${sales.voids === 1 ? 'void' : 'voids'}`} />
      </div>
      <div className="d-flex gap-3 align-items-start">
        <div className="flex-fill"><h2 className="fs-6 mb-2">Needs attention</h2>
          <Tbl heads={['What', 'Where', { h: '', ...R }]} rows={todo.length ? todo.map((t) => [t.text, t.where,
            <Link to={t.to} className="btn btn-outline-primary btn-sm">{t.pcAction || t.action}</Link>]) : [['Nothing needs you right now.', '', '']]} /></div>
        <div className="flex-fill"><h2 className="fs-6 mb-2">Revenue by payment method, today</h2>
          <Tbl heads={['Method', { h: 'Bills', ...R }, { h: 'Revenue', ...R }]} rows={[
            ...sales.by_method.map((m) => [m.method, m.bills, rm(m.revenue)]),
            [<b>Total</b>, <b>{sales.bills}</b>, <b>{rm(sales.revenue)}</b>]]} /></div>
      </div>
    </StaffPage>
  )
}

export default function Home() {
  const frame = useFrame()
  const { refreshLow } = useStaffData()
  const { data, refresh } = usePolling(() => get('/api/home/summary'))
  const toCheck = data?.payments_to_check || 0     // online payments to check (API.md §10), from the same 5 s poll
  if (!data) return <StaffPage title="Home" tab="Home" act="Home" />
  if (frame === 'pc' && data.sales) return <OwnerHome d={data} toCheck={toCheck} />
  return <PhoneHome d={data} toCheck={toCheck} onChanged={() => { refresh(); refreshLow() }} />
}
