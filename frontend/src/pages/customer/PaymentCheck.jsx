// Customer page after an online payment that the gateway took but we could not add to the bill
// (e.g. the cashier had already taken payment for the table, or the bill changed while paying). Issue #7, API.md §10.
// The table's QR may already be replaced, so this page only needs the gateway's reference.
import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { pub } from '../../api/client'
import { Alert, Btn, Kv, Tile, rm } from '../../components/lib'
import { fmtTime } from '../../components/format'
import { usePolling } from '../../components/usePolling'
import { CustomerHeader, CustomerPage } from '../../layout/frames'

// The reference, large, for the customer to show the cashier
const RefBox = ({ value }) => (
  <div className="qs-refbox" role="group" aria-label="Payment reference">
    <div className="small text-body-secondary">Reference</div>
    <div className="qs-refbox-v">{value}</div>
  </div>
)

export default function PaymentCheck() {
  const { ref } = useParams()
  const nav = useNavigate()
  const [live, setLive] = useState(true)           // poll while the result is still coming or staff still have to check it
  const { data: c, error } = usePolling(() => pub.get(`/api/public/payment-check/${ref}`), [ref],
    { interval: 5000, enabled: live })
  useEffect(() => {
    if (!c) return
    if (c.receipt_token) nav(`/r/${c.receipt_token}`, { replace: true })
    else if (c.status !== 'needs_review' && c.status !== 'open') setLive(false)
  }, [c, nav])
  const head = <CustomerHeader sub="Payment check" call={false} />
  const records = <Btn kind="outline-primary" block i="receipt" onClick={() => nav('/my-orders')}>My records</Btn>

  if (error && !c) {
    const missing = error.status === 404
    return (
      <CustomerPage head={head} bar={records}>
        <div className="d-flex align-items-center gap-3"><Tile icon={missing ? 'search' : 'wifi-off'} tone="gray" size="lg" />
          <h1 className="fs-4 fw-bold mb-0">{missing ? 'We could not find this payment' : 'Could not load this page'}</h1></div>
        <Alert tone={missing ? 'secondary' : 'danger'} title={missing ? 'Please show this page to the cashier.' : error.message}
          text={missing ? 'They can look it up with the reference below.' : 'Check the internet and reload the page.'} />
        <RefBox value={ref} />
      </CustomerPage>
    )
  }
  if (!c) return <CustomerPage head={head}><div className="text-body-secondary" role="status">Loading…</div></CustomerPage>

  if (c.status === 'open') {                       // the gateway has not told us the result yet
    return (
      <CustomerPage head={head} bar={records}>
        <div className="d-flex align-items-center gap-3"><Tile icon="hourglass-split" tone="wait" size="lg" />
          <div><h1 className="fs-4 fw-bold mb-0">Waiting for the payment result</h1>
            <div className="small text-body-secondary">Table {c.table_label} · {rm(c.amount)}</div></div></div>
        <div role="status"><Alert tone="secondary" title="Please keep this page open"
          text="We are checking with the payment page. Your receipt opens here by itself when the payment goes through." /></div>
        <RefBox value={c.ref} />
        <p className="small text-body-secondary mb-0">Not paid or closed the payment page? Scan the table's QR code to pay again. If money left your account, show the reference to the cashier.</p>
      </CustomerPage>
    )
  }

  if (c.status === 'closed') {                     // D60: the table was paid first, this page was closed unpaid
    return (
      <CustomerPage head={head} bar={records}>
        <div className="d-flex align-items-center gap-3"><Tile icon="check-lg" tone="gray" size="lg" />
          <div><h1 className="fs-4 fw-bold mb-0">This table has been paid</h1>
            <div className="small text-body-secondary">Table {c.table_label}</div></div></div>
        <Alert tone="secondary" icon="info-circle" title="Your payment page was closed"
          text={`Someone at your table already paid the bill, so this payment of ${rm(c.amount)} was not taken. You have not been charged.`} />
        <RefBox value={c.ref} />
      </CustomerPage>
    )
  }

  const sorted = c.status === 'resolved'
  return (
    <CustomerPage head={head} bar={records}>
      <div className="d-flex align-items-center gap-3"><Tile icon={sorted ? 'check-lg' : 'hourglass-split'} tone={sorted ? 'solid' : 'wait'} size="lg" />
        <div><h1 className="fs-4 fw-bold mb-0">{sorted ? 'Sorted out by staff' : 'We received your payment'}</h1>
          <div className="small text-body-secondary">Table {c.table_label}</div></div></div>
      {sorted
        ? <Alert tone="primary" title="Staff have sorted out this payment"
            text={`${c.resolved_at ? `Done at ${fmtTime(c.resolved_at)}. ` : ''}A refund goes back to the card, bank or e-wallet you paid with.`} />
        : <Alert tone="warning" title="It was not added to your table's bill"
            text="The bill was already paid or changed while you were paying. You will not be charged twice: staff will refund it or sort it out." />}
      <RefBox value={c.ref} />
      <div className="card"><div className="card-body d-flex flex-column gap-2">
        <Kv a="Amount" b={<span className="fw-semibold">{rm(c.amount)}</span>} />
        <Kv a="Paid with" b={c.paid_with || c.method_text} />
        <Kv a="Time" b={fmtTime(c.at)} />
      </div></div>
      {!sorted && <p className="small text-body-secondary mb-0">Show this page or the reference to the cashier. This page updates by itself.</p>}
      {sorted && <p className="small text-body-secondary mb-0">Questions? Show the reference to the cashier.</p>}
    </CustomerPage>
  )
}
