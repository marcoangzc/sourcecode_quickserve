// Customer "Your orders": every order this table has sent (earlier ones and new ones) and ONE bill
// for all of them. Add more dishes any time; the table pays once, after staff confirm everything.
import { Link, useNavigate, useParams } from 'react-router-dom'
import { pub } from '../../api/client'
import { Alert, Badge, Btn, I, Kv, Reward, Upd, rm } from '../../components/lib'
import { fmtTime } from '../../components/format'
import { usePaidRedirect } from '../../components/paidTicket'
import { usePolling } from '../../components/usePolling'
import { CustomerHeader, CustomerPage } from '../../layout/frames'
import { Totals } from './Cart'
import { ExpiredQr } from './CustomerMenu'
import { billRows } from './Pay'

const STATUS = { Pending: ['Waiting to confirm', 'wait'], Confirmed: ['Preparing', 'brand'], Served: ['Served', 'tea'],
  Rejected: ['Not accepted', 'neutral'], Cancelled: ['Cancelled', 'neutral'] }

const PAYS = { Online: 'Pays online', Cash: 'Pays at the counter' }

// "Order #238 is waiting…" / "Orders #238, #239 and #240 are waiting…" (#59)
const waitingTitle = (ids) => {
  const n = ids.map((x) => `#${x}`)
  return n.length === 1 ? `Order ${n[0]} is waiting for staff to confirm`
    : `Orders ${n.slice(0, -1).join(', ')} and ${n[n.length - 1]} are waiting for staff to confirm`
}

const OFF = (o) => o.status === 'Rejected' || o.status === 'Cancelled'

function OrderCard({ o, onOpen }) {
  const [label, tone] = STATUS[o.status] || [o.status, 'neutral']
  const off = o.status === 'Rejected' || o.status === 'Cancelled'
  return (
    <button type="button" className={`card text-start w-100${off ? ' opacity-75' : ''}`} onClick={onOpen}>
      <div className="card-body d-flex flex-column gap-1 small p-3">
        <div className="d-flex justify-content-between align-items-center gap-2">
          <span className="fw-semibold fs-6">Order #{o.order_id}</span>
          <span className="d-flex align-items-center gap-2"><span className="text-secondary">{fmtTime(o.created_at)}</span><Badge tone={tone}>{label}</Badge></span></div>
        {/* #59: how this order will be paid, and whether staff changed it (same warning look as the order page) */}
        <div className="d-flex align-items-center justify-content-between gap-2 text-secondary">
          <span>{PAYS[o.payment_method ?? o.method] || ''}</span>
          {o.changed && !off && <Badge tone="wait"><I n="pencil" /> Changed by staff</Badge>}</div>
        {o.lines.map((l) => <Kv key={l.item_id} a={l.is_reward ? <>{l.quantity} × {l.name} <Reward price={false} /></> : `${l.quantity} × ${l.name}`}
          b={off ? <s>{rm(l.line_total)}</s> : rm(l.line_total)} />)}
        {off && o.reason && <div className="text-secondary">Reason: {o.reason}</div>}
      </div>
    </button>
  )
}

export default function TableOrders() {
  const { token } = useParams()
  const nav = useNavigate()
  usePaidRedirect()
  const { data: d, error } = usePolling(() => pub.get('/api/public/table-orders', { table_token: token }), [token])
  const expired = error?.status === 410
  // every hook runs before the expired screen returns, so the hook order never changes (#42)
  const call = usePolling(() => pub.get('/api/public/service-requests', { table_token: token }), [token], { enabled: !expired })
  if (expired) return <ExpiredQr />          // same screen as /t/<token>: paid / replaced / removed, receipt link (#39)
  const callWaiter = async () => { try { await pub.post('/api/public/service-requests', { table_token: token }) } catch { /* open */ } call.refresh() }
  const head = <CustomerHeader back={`/t/${token}`} sub={d ? `Table ${d.table.label}` : ''} call={d ? (call.data?.open ? 'called' : true) : false} onCall={callWaiter} />
  if (!d) return <CustomerPage head={head} />
  const pending = d.pending_orders.length > 0
  const billable = d.bill.lines.length > 0
  const more = <Btn kind="outline-primary" block onClick={() => nav(`/t/${token}`)}>Add more dishes</Btn>
  return (
    <CustomerPage head={head} bar={<>
      <Btn lg block dis={!billable || pending} onClick={() => nav(`/t/${token}/pay`)}>{billable ? `Pay for the table · ${rm(d.bill.total)}` : 'Pay for the table'}</Btn>{more}</>}>
      <h1 className="fs-4">Your orders</h1>
      {d.orders.length === 0 && <Alert tone="secondary" title="No orders yet" text="Choose dishes from the menu and send your order." />}
      {pending && <Alert tone="warning" title={waitingTitle(d.pending_orders)}
        text={`You can pay once ${d.pending_orders.length === 1 ? 'it is' : 'they are'} confirmed. Everything is paid together in one bill.`} />}
      {/* Active orders first (newest on top); this phone's not-accepted / cancelled ones after them (§11: other phones' are not listed) */}
      <div className="d-flex flex-column gap-2">
        {[...d.orders].reverse().filter((o) => !OFF(o)).map((o) => <OrderCard key={o.order_id} o={o} onOpen={() => nav(`/t/${token}/order/${o.order_id}`)} />)}</div>
      {d.orders.some(OFF) && <>
        <h2 className="fs-6 mb-0">Not accepted or cancelled</h2>
        <div className="d-flex flex-column gap-2">
          {[...d.orders].reverse().filter(OFF).map((o) => <OrderCard key={o.order_id} o={o} onOpen={() => nav(`/t/${token}/order/${o.order_id}`)} />)}</div></>}
      {billable && (<>
        <h2 className="fs-6 mb-0">One bill for the table</h2>
        <div className="small text-body-secondary">Confirmed and served orders.</div>
        <Totals rows={billRows(d.bill)} total={rm(d.bill.total)} round={d.bill} />
      </>)}
      <div className="d-flex justify-content-between align-items-center"><Link to="/my-orders" className="small">My records</Link><Upd /></div>
    </CustomerPage>
  )
}
