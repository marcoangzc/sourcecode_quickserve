// Board: customer → cart-status · Order status (Waiting for confirmation, Confirmed, Changed by staff,
// Waiter already called, Rejected by staff, Served). Polled every 5 s (FR-OR-01/03).
import { LinkError, idError } from '../../components/LoadError'
import { useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { pub } from '../../api/client'
import { Alert, Badge, Btn, I, Kv, Upd, rm } from '../../components/lib'
import { fmtAgo, fmtTime } from '../../components/format'
import { usePolling } from '../../components/usePolling'
import { CustomerHeader, CustomerPage } from '../../layout/frames'
import { ExpiredQr } from './CustomerMenu'
import { usePaidRedirect } from '../../components/paidTicket'

function Steps({ n }) {
  const cls = (k) => (n >= k ? 'done' : n === k - 1 ? 'now' : '')
  return (
    <div className="qs-steps">
      <div className="done"><div className="dot"><I n="check-lg" /></div>Sent</div>
      {/* one name per state on every customer page (#34): not yet confirmed = "Waiting to confirm", confirmed = "Preparing" */}
      <div className={n >= 1 ? 'done' : 'now'}><div className="dot"><I n={n >= 1 ? 'check-lg' : 'clock'} /></div>{n >= 1 ? 'Preparing' : 'Waiting to confirm'}</div>
      <div className={cls(2)}><div className="dot">{n >= 2 ? <I n="check-lg" /> : n === 1 ? <I n="clock" /> : null}</div>Served</div>
    </div>
  )
}

const line = (l) => `${l.quantity} × ${l.name}`

function Summary({ o }) {
  return (
    <div className="card"><div className="card-body d-flex flex-column gap-2 small">
      <div className="d-flex justify-content-between align-items-center"><h2 className="fs-6">Order #{o.order_id}</h2>
        <span className="text-secondary">{fmtTime(o.created_at)}</span></div>
      {o.lines.map((l) => <div key={l.item_id}><Kv a={line(l)} b={rm(l.line_total)} />{l.note && <div className="text-secondary">Note: {l.note}</div>}</div>)}
      <hr className="my-1" />
      <Kv a="Total incl. service charge and SST" b={rm(o.total)} cls="fw-semibold" />
      <Kv a={<span className="text-secondary">You will pay</span>} b={o.payment_method === 'Online' ? 'Online' : 'At the counter'} />
    </div></div>
  )
}

function changeText(o) {
  // worded from the difference (#48): raised / cut / added / removed. An added dish comes with
  // was_quantity 0 (backend: see docs/frontend-qa-round2-notes.md)
  const parts = o.lines.filter((l) => l.was_quantity !== null && l.was_quantity !== undefined).map((l) =>
    (l.was_quantity === 0 ? `${l.quantity} × ${l.name} added`
      : l.quantity > l.was_quantity ? `${l.name} raised to ${l.quantity}` : `${l.name} cut to ${l.quantity}`))
  o.removed.forEach((r) => parts.push(`${r.name} removed`))
  return parts.length ? `${parts.join(', ')}.` : 'Check the dishes below.'
}

export default function OrderStatus() {
  const { token, id } = useParams()
  const nav = useNavigate()
  usePaidRedirect()                       // paid at the counter → this phone opens the receipt
  const { data: o, error } = usePolling(() => pub.get(`/api/public/orders/${id}`, { table_token: token }), [token, id])
  const call = usePolling(() => pub.get('/api/public/service-requests', { table_token: token }), [token])
  // "OK, continue" is remembered for the order as it is now; a later staff edit shows again (#10)
  const [okFor, setOkFor] = useState(() => { try { return sessionStorage.getItem(`qs_ok_${id}`) } catch { return null } })
  if (error?.status === 410) return <ExpiredQr />
  const called = call.data?.open
  const callWaiter = async () => { try { await pub.post('/api/public/service-requests', { table_token: token }) } catch { /* open */ } call.refresh() }
  const head = <CustomerHeader back={`/t/${token}`} sub={o ? `Table ${o.table_label}` : ''} call={called ? 'called' : !!o} onCall={callWaiter} />
  if (!o && error) return <CustomerPage head={head}><LinkError error={idError(error, 'This order was not found.')} /></CustomerPage>
  if (!o) return <CustomerPage head={head} />
  const menu = () => nav(`/t/${token}`)
  const pay = <Btn lg block onClick={() => nav(`/t/${token}/orders`)}>Your orders and bill</Btn>
  const more = <Btn kind="outline-primary" block onClick={menu}>Add more dishes</Btn>

  if (o.status === 'Rejected' || o.status === 'Cancelled') {
    return (
      <CustomerPage head={head} bar={<><Btn lg block i="bell" onClick={callWaiter} dis={called}>Ask a waiter</Btn><Btn kind="outline-primary" block onClick={menu}>Back to menu</Btn></>}>
        <h1 className="fs-4">Order status</h1>
        <Alert tone="danger" icon="x-circle" title={o.status === 'Rejected' ? 'Your order was not accepted' : 'Your order was cancelled'} text={`Reason: ${o.reason}`} />
        <div className="card"><div className="card-body d-flex flex-column gap-2 small text-secondary">
          <div className="d-flex justify-content-between align-items-center"><h2 className="fs-6 text-body">Order #{o.order_id}</h2>
            <Badge tone="neutral">{o.status === 'Rejected' ? 'Not accepted' : 'Cancelled'}</Badge></div>
          {o.lines.map((l) => <Kv key={l.item_id} a={line(l)} b={rm(l.line_total)} />)}</div></div>
      </CustomerPage>
    )
  }
  const version = o.lines.map((l) => `${l.item_id}:${l.quantity}`).join(';')
  if (o.status === 'Pending' && o.changed && okFor !== version) {
    const ok = () => { try { sessionStorage.setItem(`qs_ok_${id}`, version) } catch { /* ignore */ } setOkFor(version) }
    return (
      <CustomerPage head={head} bar={<><Btn lg block onClick={ok}>OK, continue</Btn><Btn kind="outline-secondary" block i="bell" onClick={callWaiter} dis={called}>Ask a waiter</Btn></>}>
        <h1 className="fs-4">Order status</h1><Steps n={0} />
        <Alert tone="warning" icon="pencil" title="Staff changed your order" text={changeText(o)} />
        <div className="card"><div className="card-body d-flex flex-column gap-2 small"><h2 className="fs-6">Order #{o.order_id}</h2>
          {o.lines.map((l) => (
            <Kv key={l.item_id} a={<span>{l.was_quantity != null && l.was_quantity !== 0 && <span className="qs-was">{l.was_quantity}</span>} {l.quantity} × {l.name}</span>}
              b={<span>{l.was_total != null && <span className="qs-was">{rm(l.was_total)}</span>} {rm(l.line_total)}</span>} />))}
          {o.removed.map((r) => <Kv key={r.item_id} a={<span className="qs-was">{r.was_quantity} × {r.name}</span>} b={<span className="qs-was">{rm(r.was_total)}</span>} />)}
          <hr className="my-1" />
          <Kv a="New total incl. service charge and SST" b={<span>{o.was_total && <span className="qs-was">{rm(o.was_total)}</span>} {rm(o.total)}</span>} cls="fw-semibold" />
        </div></div>
      </CustomerPage>
    )
  }
  const n = o.status === 'Served' ? 2 : o.status === 'Confirmed' ? 1 : 0
  const al = called ? <Alert tone="primary" icon="bell-fill" title={`Waiter called ${fmtAgo(call.data.minutes_ago)}`} />
    : n === 0 ? <Alert tone="warning" title="Waiting for staff to confirm" />
      : n === 1 ? <Alert tone="primary" title={`Confirmed by ${o.confirmed_by} at ${fmtTime(o.confirmed_at)}`} text="The kitchen is preparing your food." />
        : <Alert tone="primary" title="All dishes served" text="Pay whenever you are ready." />
  const bar = <>{pay}{more}</>     // all orders of the table and one bill: pay once for everything
  return (
    <CustomerPage head={head} bar={bar}>
      <h1 className="fs-4">Order status</h1><Steps n={n} />{al}<Summary o={o} />
      <div className="text-center"><Upd /></div>
    </CustomerPage>
  )
}
