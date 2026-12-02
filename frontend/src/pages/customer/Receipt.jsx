// Board: customer → e-receipt · Paid. FR-PY-01. Opens right after payment and later from its link.
// (Split this bill → step 8.)
import { useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { pub } from '../../api/client'
import QrImage from '../../components/QrImage'
import { Alert, Btn, Kv, Tile, rm } from '../../components/lib'
import { fmtInt, fmtTime } from '../../components/format'
import { useLoad } from '../../components/usePolling'
import { CustomerHeader, CustomerPage } from '../../layout/frames'
import { Totals } from './Cart'
import { Items, billRows } from './Pay'

const when = (iso) => {
  const d = new Date(iso)
  return `${d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'Asia/Kuala_Lumpur' }).replace('Sept', 'Sep')}, ${fmtTime(iso)}`
}

export default function Receipt() {
  const { token } = useParams()
  const nav = useNavigate()
  const { data: r, error } = useLoad(() => pub.get(`/api/public/receipts/${token}`), [token])
  const [copied, setCopied] = useState(false)
  const [splitErr, setSplitErr] = useState(null)
  const link = `${window.location.origin}/r/${token}`
  const share = async () => {
    try { if (navigator.share) await navigator.share({ title: 'Receipt', url: link }); else { await navigator.clipboard.writeText(link); setCopied(true) } } catch { /* cancelled */ }
  }
  const head = <CustomerHeader sub="" call={false} />
  if (error) return <CustomerPage head={head}><Alert tone="danger" title={error.message} /></CustomerPage>
  if (!r) return <CustomerPage head={head} />
  const split = async () => {
    setSplitErr(null)
    try {
      const s = await pub.post('/api/public/splits', { receipt_token: token })
      nav(`/r/${token}/split/${s.split_token}`)
    } catch (e) { setSplitErr(e.message) }           // #15
  }
  // #38: sharing the receipt is the main action; splitting is offered beside it, and once a split exists
  // the button opens it instead of starting another one
  const partRefund = r.status === 'Refunded' && Number(r.refund_amount) < Number(r.total)
  const paidLook = r.status === 'Paid' || partRefund
  const sp = r.split
  const spGone = sp?.status === 'Open' && new Date(sp.expires_at) < new Date()      // link expired, nothing to open
  const splitBtn = r.status !== 'Paid' || spGone ? null
    : sp ? <Btn kind="outline-primary" block i="people" onClick={() => nav(`/r/${token}/split/${sp.token}`)}>{sp.status === 'Completed' ? 'See who owes what' : 'Open the bill split'}</Btn>
      : <Btn kind="outline-primary" block i="people" onClick={split}>Split this bill</Btn>
  return (
    <CustomerPage head={head} bar={<>
      <Btn lg block i="share" onClick={share}>{copied ? 'Link copied' : 'Share receipt'}</Btn>{splitBtn}
      <Btn kind="link" block i="receipt" onClick={() => nav('/my-orders')}>My records</Btn></>}>
      <div className="d-flex align-items-center gap-3">
        {/* a voided or fully refunded receipt does not say "Paid" (#47); a partial refund keeps "Paid" and
            says how much came back below (N2, QA run 2026-11-26) */}
        <Tile icon={paidLook ? 'check-lg' : 'slash-circle'} tone={paidLook ? 'solid' : 'gray'} size="lg" />
        <div><h1 className="fs-4 fw-bold">{paidLook ? <>Paid {rm(r.total)}</>
          : <>{r.status} <s className="text-body-secondary">{rm(r.total)}</s></>}</h1>
          <div className="small text-secondary">{paidLook ? 'Thank you for dining with us' : 'This receipt is kept for your records.'}</div></div></div>
      {splitErr && <Alert tone="danger" title={splitErr} />}
      {r.status !== 'Paid' && <Alert tone="secondary" icon="slash-circle" title={r.status === 'Voided' ? 'This payment was voided' : `Refunded ${rm(r.refund_amount)}`}
        text={partRefund ? `Of ${rm(r.total)} paid.` : undefined} />}
      <div className="small text-body-secondary">Receipt {r.receipt_no}<br />{when(r.paid_at)} · Table {r.table_label} · {r.method_text}</div>
      <Items lines={r.lines} />
      <Totals rows={billRows(r)} total={rm(r.total)} round={r} />
      {r.method === 'Cash' && r.cash_tendered && <div className="d-flex flex-column gap-1">
        <Kv a="Cash" b={rm(r.cash_tendered)} /><Kv a="Change" b={rm(r.change)} cls="fw-semibold" /></div>}
      {r.member && <div className="qs-opt"><Tile icon="star-fill" tone="c-orange" /><span className="flex-grow-1">
        <span className="d-block fw-semibold">Points earned: +{r.points_earned}</span>
        <span className="d-block small text-body-secondary">{r.member.name} · Balance: {fmtInt(r.member.points)}</span></span></div>}
      {/* the QR is for opening this receipt on another device; on the phone it would point at itself (#38) */}
      <div className="d-none d-md-flex align-items-center gap-3 border rounded p-3"><QrImage value={link} size={96} alt="Receipt QR code" />
        <div className="small"><div className="fw-medium">Keep this receipt</div><div className="text-break">{link.replace(/^https?:\/\//, '')}</div></div></div>
    </CustomerPage>
  )
}
