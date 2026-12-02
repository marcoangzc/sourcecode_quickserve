// Board: customer → e-receipt · Split started, and split-bill (Join with name, Name already taken,
// Claiming (live), Unclaimed blocks completion, My share and receipt). FR-PY-05 – the unique feature.
// Every phone polls every 5 s, so everyone's ticks appear on all phones.
import { LinkError } from '../../components/LoadError'
import { useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { pub } from '../../api/client'
import QrImage from '../../components/QrImage'
import { ActBtn, Alert, Badge, Btn, Field, I, Kv, Modal, Tile, Upd, rm } from '../../components/lib'
import { fmtTime } from '../../components/format'
import { useLoad, usePolling } from '../../components/usePolling'
import { CustomerHeader, CustomerPage, RESTAURANT } from '../../layout/frames'

const store = {
  get: (k) => { try { return localStorage.getItem(k) } catch { return null } },
  set: (k, v) => { try { localStorage.setItem(k, v) } catch { /* private mode */ } },
}
const meKey = (s) => `qs_split_me_${s}`
const payerKey = (s) => `qs_split_payer_${s}`
const until = (iso) => `${new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'Asia/Kuala_Lumpur' }).replace('Sept', 'Sep')}, ${fmtTime(iso)}`

// e-receipt · Split started (payer)
export function SplitStarted() {
  const { token, split } = useParams()
  const nav = useNavigate()
  const { data, error } = useLoad(() => pub.get(`/api/public/splits/${split}`), [split])
  const [copied, setCopied] = useState(null)      // 'ok' | 'failed'
  const link = `${window.location.origin}/s/${split}`
  // #62: this phone is remembered as the payer only once the split exists and really belongs to this
  // receipt (the receipt names its split); a bad link leaves nothing behind
  useEffect(() => {
    if (!data) return undefined
    let gone = false
    pub.get(`/api/public/receipts/${token}`)
      .then((r) => { if (!gone && r.split?.token === split) store.set(payerKey(split), token) })
      .catch(() => { /* not this phone's receipt: nothing stored */ })
    return () => { gone = true }
  }, [data, token, split])
  // #62: "Copied" only when the clipboard took it; otherwise say how to copy by hand
  const copy = async () => {
    try { await navigator.clipboard.writeText(link); setCopied('ok') } catch { setCopied('failed') }
  }
  if (error) return <CustomerPage head={<CustomerHeader back={`/r/${token}`} sub="" call={false} />}><LinkError error={error} /></CustomerPage>
  return (
    <CustomerPage head={<CustomerHeader back={`/r/${token}`} sub="" call={false} />} bar={<Btn lg block onClick={() => nav(`/s/${split}`)}>Open the split</Btn>}>
      <div><h1 className="fs-4">Share with your table</h1><p className="mb-0 text-body-secondary">Each diner scans and ticks what they ate.</p></div>
      <div className="d-flex justify-content-center py-2"><QrImage value={link} size={200} alt="Split QR code" /></div>
      <div className="d-flex gap-2 align-items-end"><Field label="Split link" value={link.replace(/^https?:\/\//, '')} c="flex-grow-1" readOnly />
        <Btn kind="outline-primary" onClick={copy}>{copied === 'ok' ? 'Copied' : 'Copy'}</Btn></div>
      {copied === 'failed' && <div className="small text-danger" role="alert">Couldn't copy. Select the link and copy it.</div>}
      {data && <Alert tone="secondary" icon="clock" text={`Valid until ${until(data.expires_at)}`} />}
    </CustomerPage>
  )
}

function Head({ v, who }) {
  return (
    <header className="qs-chd"><div className="flex-grow-1 min-w-0"><div className="qs-chd-k">{RESTAURANT}{v ? `, table ${v.table_label}` : ''}</div>
      <div className="qs-chd-t">Split the bill</div>{v && <div className="qs-chd-s">{rm(v.total)} paid by {v.payer || 'the payer'}</div>}</div>
      {who && <Badge tone="brand">{who}</Badge>}</header>
  )
}

function PortionRow({ p, meId, on, onToggle, dis }) {
  const who = p.claimed_by
  const others = who.filter((w) => w.participant_id !== meId).map((w) => w.name)
  const text = !who.length ? 'Not claimed yet'
    : on ? (others.length ? `${others.join(' and ')} and you · ${rm(p.each)} each` : 'You')
      : (who.length > 1 ? `${others.join(' and ')} · ${rm(p.each)} each` : others[0])
  const un = !who.length
  return (
    <label className={`qs-opt${on ? ' on' : ''}${un ? ' warn' : ''}`}>
      <input className="form-check-input mt-0 flex-shrink-0" type="checkbox" checked={on} disabled={dis} onChange={onToggle} />
      <span className="flex-grow-1"><span className="d-block fw-medium">{p.name}</span>
        <span className={`d-block small ${un ? 'fw-medium' : 'text-body-secondary'}`} style={un ? { color: '#664D03' } : undefined}>{text}</span></span>
      <span className="small fw-semibold text-nowrap">{rm(p.price)}</span></label>
  )
}

const key = (p) => `${p.order_id}-${p.item_id}-${p.portion_no}`
const body = (p) => ({ order_id: p.order_id, item_id: p.item_id, portion_no: p.portion_no })

export function SplitPage() {
  const { split } = useParams()
  const nav = useNavigate()
  const [me, setMe] = useState(() => store.get(meKey(split)))
  const payerToken = store.get(payerKey(split))
  const { data: v, error, refresh, setData } = usePolling(() => pub.get(`/api/public/splits/${split}`, { me }), [split, me])
  const [name, setName] = useState('')
  const [err, setErr] = useState(null)
  const [sheet, setSheet] = useState(null)
  const want = useRef(null)                     // claims I asked for, not yet confirmed by the server (#22)
  const saves = useRef(0)
  const queue = useRef(Promise.resolve())
  const [, bump] = useState(0)                   // re-render when `want` changes
  // completed: open my receipt – from an effect, never while rendering (#49)
  const done = v?.status === 'Completed' && !!me
  useEffect(() => { if (done) nav(`/sr/${me}`, { replace: true }) }, [done, me, nav])
  if (error?.status === 410) {
    return <CustomerPage head={<Head />}><div className="text-center d-flex flex-column align-items-center gap-2 py-5"><Tile icon="clock" tone="gray" size="xl" />
      <h1 className="fs-4 mt-2">This split link has expired</h1><div className="text-body-secondary">Split links work for 24 hours after payment.</div></div></CustomerPage>
  }
  if (!v && error) return <CustomerPage head={<Head />}><LinkError error={error} /></CustomerPage>
  if (!v) return <CustomerPage head={<Head />} />
  if (done) return <CustomerPage head={<Head />} />

  if (!v.me) {
    const join = async () => {
      try {
        const r = await pub.post(`/api/public/splits/${split}/participants`, { name, payer_token: payerToken })
        store.set(meKey(split), r.participant_receipt_token); setMe(r.participant_receipt_token)
      } catch (e) { setErr(e.fields?.name || e.message) }
    }
    const here = v.participants.map((p) => p.name)
    return (
      <CustomerPage head={<Head v={v} />} bar={<Btn lg block onClick={join}>Join the split</Btn>}>
        <div><h1 className="h-page">Who are you?</h1><p className="mb-0 text-body-secondary">No account needed.</p></div>
        <Field label="Your name" value={name} onChange={(x) => { setName(x); setErr(null) }} err={err} maxLength={40}
          help={err ? '' : here.length ? `Already here: ${here.join(', ')}` : ''} autoComplete="given-name" />
      </CustomerPage>
    )
  }
  const mine = new Set(v.portions.filter((p) => p.claimed_by.some((w) => w.participant_id === v.me.participant_id)).map(key))
  const shown = want.current || mine             // what the checkboxes show while a save is on its way
  // #22: two quick toggles (a double-click on the row's label) each start from the latest intended
  // claims, not from the last server answer, and the saves go one after another with the latest set,
  // so a double-click toggles off and on again instead of removing the claim twice
  const toggle = (p) => {
    const next = new Set(want.current || mine)
    if (next.has(key(p))) next.delete(key(p)); else next.add(key(p))
    want.current = next; bump((x) => x + 1)
    const n = ++saves.current
    queue.current = queue.current.then(async () => {
      if (n !== saves.current) return                    // a newer toggle will send the latest set
      try {
        const r = await pub.put(`/api/public/splits/${split}/claims`, { participant_receipt_token: me, claims: v.portions.filter((x) => want.current.has(key(x))).map(body) })
        if (n === saves.current) { want.current = null; setData(r) }
      } catch (e) { want.current = null; setErr(e.message); refresh() }
    })
  }
  const rows = v.portions.map((p) => <PortionRow key={key(p)} p={p} meId={v.me.participant_id} on={shown.has(key(p))} onToggle={() => toggle(p)} dis={v.status !== 'Open'} />)

  if (!v.me.is_payer) {
    return (
      <CustomerPage head={<Head v={v} who={v.me.name} />}
        bar={<><Kv a="Your share so far" b={rm(v.me.share_so_far)} cls="fs-5 fw-semibold" /><div className="small text-body-secondary">Includes voucher, service charge and SST.</div></>}>
        <div className="d-flex justify-content-between align-items-center"><h1 className="fs-5">Tick what you ate</h1><Upd /></div>
        {rows}
      </CustomerPage>
    )
  }
  // payer view
  const payer = (path, b) => pub.post(`/api/public/splits/${split}/payer/${path}`, { payer_token: me, ...b }).then(refresh)
  const complete = async () => {
    try { await pub.post(`/api/public/splits/${split}/complete`, { payer_token: me }); nav(`/sr/${me}`, { replace: true }) } catch (e) { setErr(e.message) }
  }
  const n = v.unclaimed.length
  const others = v.participants.filter((p) => !p.is_payer)
  const modal = sheet === 'add' ? <AddDiner onClose={() => setSheet(null)} onAdd={(nm) => payer('add-diner', { name: nm }).then(() => setSheet(null))} />
    : sheet?.p ? (
      <Modal title={`Who had ${sheet.p.name}?`} sheet onClose={() => setSheet(null)} foot={<Btn kind="outline-secondary" onClick={() => setSheet(null)}>Close</Btn>}>
        <div className="d-flex flex-column gap-2">{v.participants.map((d) => {
          const on = sheet.p.claimed_by.some((w) => w.participant_id === d.participant_id)
          return <label key={d.participant_id} className={`qs-opt${on ? ' on' : ''}`}><span className="flex-grow-1 fw-semibold">{d.is_payer ? `${d.name} (you)` : d.name}</span>
            <input className="form-check-input mt-0" type="checkbox" checked={on} onChange={() => payer('assign', { participant_id: d.participant_id, portion: body(sheet.p), on: !on }).then(() => setSheet(null))} /></label>
        })}</div></Modal>)
    : sheet?.remove ? (                                 // confirm before removing a diner (#22)
      <Modal title={`Remove ${sheet.remove.name}?`} sheet onClose={() => setSheet(null)}
        foot={<><Btn kind="outline-secondary" onClick={() => setSheet(null)}>Keep {sheet.remove.name}</Btn>
          <ActBtn kind="danger" busy="Removing…" onClick={() => payer('remove-diner', { participant_id: sheet.remove.participant_id })
            .catch((e) => setErr(e.message)).finally(() => setSheet(null))}>Remove</ActBtn></>}>
        <div>The portions {sheet.remove.name} ticked become unclaimed again.</div></Modal>) : null
  return (
    <CustomerPage head={<Head v={v} who={`${v.me.name} · payer`} />} modal={modal}
      bar={<><Btn lg block dis={n > 0} onClick={complete}>Complete split</Btn>
        {n > 0 && <div className="small text-center" style={{ color: '#664D03' }}>Unclaimed: {v.unclaimed.join(', ')}</div>}</>}>
      {n > 0 && <Alert tone="warning" icon="exclamation-circle-fill" title={`${n} ${n === 1 ? 'portion is' : 'portions are'} not claimed`} />}
      {err && <Alert tone="danger" title={err} />}
      <div><h2 className="fs-6 mb-2">Diners</h2><div className="d-flex flex-wrap gap-2">
        <span className="badge qs-b-outline d-inline-flex align-items-center gap-2 py-2">{v.me.name} (you)</span>
        {others.map((d) => <span key={d.participant_id} className="badge qs-b-outline d-inline-flex align-items-center gap-2 py-2">{d.name}
          <button type="button" className="btn p-0 border-0" style={{ minHeight: 0 }} aria-label={`Remove ${d.name}`} onClick={() => setSheet({ remove: d })}><I n="x-lg" /></button></span>)}</div></div>
      <Btn kind="outline-primary" i="person-plus" block onClick={() => setSheet('add')}>Add a diner without a phone</Btn>
      <div className="d-flex justify-content-between align-items-center"><h2 className="fs-6 mb-0">Portions</h2><Upd /></div>
      {v.portions.map((p) => (!p.claimed_by.length
        ? <div key={key(p)} className="d-flex gap-2 align-items-stretch"><div className="flex-grow-1">
          <PortionRow p={p} meId={v.me.participant_id} on={shown.has(key(p))} onToggle={() => toggle(p)} /></div>
          <Btn kind="outline-primary" onClick={() => setSheet({ p })}>Assign</Btn></div>
        // #22: opening "Who had…" is its own button; the row's checkbox only toggles my claim, so a
        // double-click can no longer untick it on the way
        : <div key={key(p)} className="d-flex gap-2 align-items-stretch"><div className="flex-grow-1">
          <PortionRow p={p} meId={v.me.participant_id} on={shown.has(key(p))} onToggle={() => toggle(p)} /></div>
          <Btn kind="outline-secondary" aria-label={`Who had ${p.name}?`} onClick={() => setSheet({ p })}>Who had…</Btn></div>))}
    </CustomerPage>
  )
}

function AddDiner({ onClose, onAdd }) {
  const [nm, setNm] = useState('')
  const [err, setErr] = useState(null)
  return (
    <Modal title="Add a diner without a phone" sheet onClose={onClose}
      foot={<><Btn kind="outline-secondary" onClick={onClose}>Cancel</Btn><Btn onClick={() => onAdd(nm).catch((e) => setErr(e.fields?.name || e.message))}>Add diner</Btn></>}>
      <Field label="Name" value={nm} onChange={(x) => { setNm(x); setErr(null) }} err={err} maxLength={40} />
    </Modal>
  )
}

// split-bill · My share and receipt
export function SplitReceipt() {
  const { ptoken } = useParams()
  const { data: r, error } = usePolling(() => pub.get(`/api/public/split-receipts/${ptoken}`), [ptoken], { interval: 15000 })
  const link = `${window.location.origin}/sr/${ptoken}`
  const [shared, setShared] = useState(null)        // 'ok' | 'failed' (clipboard path, #62)
  // #62: like the receipt page – the share sheet if there is one, otherwise the clipboard with "Link copied"
  const share = async () => {
    if (navigator.share) {
      try { await navigator.share({ title: 'My receipt', url: link }) } catch { /* cancelled */ }
      return
    }
    try { await navigator.clipboard.writeText(link); setShared('ok') } catch { setShared('failed') }
  }
  // the payer removed me: the receipt answers 404 from then on, and polling stops (#49)
  if (r && error?.status === 404) {
    return (
      <CustomerPage head={<Head />}>
        <div className="text-center d-flex flex-column align-items-center gap-2 py-5"><Tile icon="person-x" tone="gray" size="xl" />
          <h1 className="fs-4 mt-2">You were removed from this split</h1>
          <div className="text-body-secondary">The payer took you off the bill split, so there is nothing for you to pay here. Ask them if this is a mistake.</div></div>
      </CustomerPage>
    )
  }
  if (!r && error) return <CustomerPage head={<Head />}><LinkError error={error} /></CustomerPage>
  if (!r) return <CustomerPage head={<Head />} />
  const v = { table_label: r.table_label, total: r.total, payer: r.payer }
  return (
    <CustomerPage head={<Head v={v} who={r.name} />} bar={<><Btn kind="outline-primary" block i="share" onClick={share}>{shared === 'ok' ? 'Link copied' : 'Share my receipt'}</Btn>
      {shared === 'failed' && <div className="small text-danger text-center" role="alert">Couldn't copy. Select the address and copy it.</div>}</>}>
      <div className="d-flex align-items-center gap-3"><Tile icon={r.status === 'Completed' ? 'check-lg' : 'hourglass-split'} tone={r.status === 'Completed' ? 'solid' : 'wait'} size="lg" />
        <h1 className="fs-4 fw-bold">{r.status === 'Completed' ? 'Split completed' : 'Waiting for the payer to complete'}</h1></div>
      <div><div className="small text-secondary">Your share{r.is_payer ? '' : ` · pay ${r.payer}`}</div><div className="qs-mid">{rm(r.share)}</div></div>
      <div className="d-flex flex-column gap-1 small">
        {r.items.map((x, k) => <Kv key={k} a={x.shared_with > 1 ? `${x.name} (shared by ${x.shared_with})` : x.name} b={rm(x.amount)} />)}
        {Number(r.discount) > 0 && <Kv a={`Voucher ${r.voucher_code} (your part)`} b={`−${rm(r.discount)}`} cls="text-primary fw-medium" />}
        <Kv a={`Service charge (${Number(r.service_charge_rate)}%)`} b={rm(r.service_charge)} /><Kv a={`SST (${Number(r.sst_rate)}%)`} b={rm(r.sst)} />
        <hr className="my-1" /><Kv a="Your share" b={rm(r.share)} cls="fs-5 fw-semibold" /></div>
      {r.status === 'Completed' && <div className="card"><div className="card-body d-flex flex-column gap-1 small"><h2 className="fs-6 mb-1">Everyone</h2>
        {r.everyone.map((e) => <Kv key={e.name} a={`${e.name}${e.is_payer ? ' (paid the bill)' : e.is_me ? ' (you)' : ''}`} b={rm(e.share)} cls={e.is_me ? 'fw-semibold' : ''} />)}
        <hr className="my-1" /><Kv a="Bill total" b={rm(r.total)} cls="fw-semibold" /></div></div>}
      <div className="d-flex align-items-center gap-3 border rounded p-3"><QrImage value={link} size={96} alt="Your e-receipt QR code" />
        <div className="small"><div className="fw-medium">Your e-receipt</div><div className="text-break text-body-secondary">{link.replace(/^https?:\/\//, '')}</div></div></div>
    </CustomerPage>
  )
}
