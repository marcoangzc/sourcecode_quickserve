// Board: customer → join-queue (Form, Party size invalid) and my-ticket (Waiting, Edit pax, Leave the
// queue?, Are you still here?, Called, Removed by staff, No-show). FR-TB-06 – the unique feature.
// Groups ahead only, never a wait estimate. Called: the page turns teal and Android phones vibrate.
import { LinkError } from '../../components/LoadError'
import { useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { pub } from '../../api/client'
import { ActBtn, Alert, Btn, Field, I, Modal, Step, Tile, Upd } from '../../components/lib'
import { fmtTime } from '../../components/format'
import { useLoad, usePolling } from '../../components/usePolling'
import { CustomerHeader, CustomerPage, RESTAURANT } from '../../layout/frames'

const joined = (iso) => {
  const d = new Date(iso)
  return `Joined ${d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'Asia/Kuala_Lumpur' }).replace('Sept', 'Sep')}, ${fmtTime(iso)}`
}

export function JoinQueue() {
  const nav = useNavigate()
  const { data } = useLoad(() => pub.get('/api/public/queue/info'))
  const [name, setName] = useState('')
  const [pax, setPax] = useState(2)
  const [over, setOver] = useState(false)           // pressed + at the limit (#55)
  const [errs, setErrs] = useState({})
  const [busy, setBusy] = useState(false)
  const max = data?.party_limit || 8
  const join = async () => {
    setBusy(true)
    try { const r = await pub.post('/api/public/queue', { name, party_size: pax }); nav(`/q/${r.token}`, { replace: true }) }
    catch (e) { setErrs(e.fields || {}) } finally { setBusy(false) }
  }
  const n = data?.groups_waiting ?? 0
  return (
    <CustomerPage head={<CustomerHeader sub="Walk-in queue" call={false} />} bar={<Btn lg block dis={busy} onClick={join}>Get my queue number</Btn>}>
      <h1 className="h-page">Join the queue</h1>
      <Alert tone="secondary" icon="people" title={n === 0 ? 'No one in the queue' : `${n} ${n === 1 ? 'group' : 'groups'} in the queue`} text="We will call your number on this page." />
      <Field label="Your name" value={name} onChange={(v) => { setName(v); setErrs({}) }} err={errs.name} maxLength={40} autoComplete="given-name" />
      <div><div className="form-label" id="pax-l">Party size</div>
        <div className="d-flex align-items-center justify-content-between gap-3">
          {/* + stays pressable at the limit: pressing it then shows "More than 8 people?" (#55) */}
          <Step lg q={pax} min={pax <= 1} label="Party size" onDec={() => { setOver(false); setPax(pax - 1) }}
            onInc={() => (pax >= max ? setOver(true) : setPax(pax + 1))} />
          <span className="small text-secondary text-end">1 to {max} people</span></div>
        {over && pax >= max ? <div className="mt-2" role="status"><Alert tone="warning" icon="people" title={`More than ${max} people?`} text="Please ask staff at the counter." /></div>
          : <div className="form-text">{data?.own_limit ? `Up to ${max} people per group.` : `Our largest table seats ${max}.`}</div>}
        {errs.party_size && <div className="invalid-feedback d-block">{errs.party_size}</div>}</div>
    </CustomerPage>
  )
}

const QHead = () => (
  <header className="qs-qhead"><div className="qs-qlogo"><I n="shop" /></div><div className="qs-qname">{RESTAURANT}</div>
    <div className="qs-qsub"><span className="live" />Live queue</div></header>
)

function Card({ t, state, lbl, status, time, onEdit }) {
  return (
    <section className={`qs-qcard2 ${state}`} aria-label="Your queue ticket">
      <div className="lbl">{lbl || 'Your queue number'}</div>
      <div className={`no${state === 'gone' ? ' text-decoration-line-through' : ''}`}>{t.ticket_no}</div>
      <div className="meta"><span><I n="people-fill" /> {t.party_size} pax</span><span className="dot" /><span>{status || 'Waiting'}</span>
        {onEdit && <button type="button" className="pill" onClick={onEdit}>Edit pax</button>}</div>
      <div className="time">{time || joined(t.created_at)}</div>
    </section>
  )
}

// worded from the reason staff picked (#55); the customer view has sent removal_reason all along
const WHY = { 'Left without telling us': 'we could not find you', 'Took two numbers': 'you have another queue number',
  'Asked to cancel': 'cancelled as you asked', Other: 'removed by staff' }
const removedWhy = (t) => WHY[t.removal_reason] || 'removed by staff'

export function MyTicket() {
  const { token } = useParams()
  const nav = useNavigate()
  const { data: t, error, setData } = usePolling(() => pub.get(`/api/public/queue/${token}`), [token])
  const [sheet, setSheet] = useState(null)
  const [pax, setPax] = useState(2)
  const [dismissed, setDismissed] = useState(false)
  const [actErr, setActErr] = useState(null)       // e.g. 409: staff changed the ticket meanwhile (#15)
  const last = useRef(null)
  useEffect(() => {
    if (t?.status === 'Called' && last.current !== 'Called') { try { navigator.vibrate?.([400, 200, 400, 200, 400]) } catch { /* iPhone */ } }
    last.current = t?.status
  }, [t?.status])
  if (!t && error) {
    return <CustomerPage head={<QHead />} bar={<Btn lg block onClick={() => nav('/q')}>Join the queue</Btn>}><LinkError error={error} /></CustomerPage>
  }
  if (!t) return <CustomerPage head={<QHead />} />
  const act = async (path, body) => {
    setActErr(null)
    try { setData(await (body ? pub.patch(`/api/public/queue/${token}`, body) : pub.post(`/api/public/queue/${token}/${path}`))) }
    catch (e) {
      setActErr(e.fields?.party_size || e.message)
      try { setData(await pub.get(`/api/public/queue/${token}`)) } catch { /* the poll shows it */ }   // show the ticket as it is now
    }
    setSheet(null)
  }
  const again = <Btn lg block onClick={() => nav('/q')}>Get a new queue number</Btn>
  const still = t.ask_still_here && !dismissed && !sheet

  if (t.status === 'Called') {
    return (
      <CustomerPage bg="qs-teal" head={<QHead />}>
        {actErr && <Alert tone="warning" title={actErr} />}
        <Card t={t} state="called" lbl="Your table is ready" status={`Called ${fmtTime(t.called_at)}`} time="Please come to the counter now" />
        <div className="qs-heldcard"><div className="fw-bold">Show this number to our staff</div><div className="small">Table held until {fmtTime(t.held_until)}</div></div>
      </CustomerPage>
    )
  }
  if (t.status === 'Removed') {
    return (
      <CustomerPage head={<QHead />} bar={again}>
        <Card t={t} state="gone" lbl="This ticket was cancelled" status="Removed by staff" time={`${fmtTime(t.closed_at)}: ${removedWhy(t)}`} />
        <Alert tone="secondary" icon="info-circle" title="Still here?" text={`Ask staff by ${fmtTime(t.restore_by)} to restore it.`} />
      </CustomerPage>
    )
  }
  if (t.status === 'NoShow') {
    return (
      <CustomerPage head={<QHead />} bar={again}>
        <Card t={t} state="gone" lbl="This ticket has expired" status="No-show" time={`Called ${fmtTime(t.called_at)}, released ${fmtTime(t.closed_at)}`} />
        <Alert tone="secondary" text="Still here? Ask staff at the counter." />
      </CustomerPage>
    )
  }
  if (t.status === 'Left' || t.status === 'Seated') {
    return (
      <CustomerPage head={<QHead />} bar={t.status === 'Left' ? again : null}>
        <Card t={t} state="gone" lbl={t.status === 'Left' ? 'You left the queue' : 'Enjoy your meal'} status={t.status === 'Left' ? 'Left' : 'Seated'} />
      </CustomerPage>
    )
  }
  const modal = sheet === 'pax' ? (
    <Modal title="How many people?" sheet onClose={() => setSheet(null)}
      foot={<><Btn kind="outline-secondary" onClick={() => setSheet(null)}>Cancel</Btn><Btn onClick={() => act(null, { party_size: pax })}>Save</Btn></>}>
      <div className="d-flex align-items-center justify-content-between"><span className="fw-semibold">Party size</span>
        <Step q={pax} min={pax <= 1} max={pax >= t.party_limit} label="Party size" onDec={() => setPax(pax - 1)} onInc={() => setPax(pax + 1)} /></div>
      <div className="small text-secondary">1 to {t.party_limit} people. Your place is kept.</div>
    </Modal>
  ) : sheet === 'leave' ? (
    <Modal title="Leave the queue?" sheet onClose={() => setSheet(null)}
      foot={<><Btn kind="outline-secondary" onClick={() => setSheet(null)}>Stay in queue</Btn><ActBtn kind="danger" busy="Leaving…" onClick={() => act('leave')}>Leave queue</ActBtn></>}>
      <div>{t.ticket_no} will be cancelled.</div>
    </Modal>
  ) : still ? (
    <Modal title="Are you still nearby?" sheet onClose={() => setDismissed(true)}
      foot={<><Btn kind="outline-secondary" onClick={() => setSheet('leave')}>Leave the queue</Btn><Btn i="check-lg" onClick={() => act('here')}>I'm here</Btn></>}>
      <div className="d-flex flex-column align-items-center text-center gap-2"><Tile icon="person-check" tone="c-blue" size="xl" /><div>2 groups ahead of you.</div></div>
    </Modal>
  ) : null
  return (
    <CustomerPage head={<QHead />} modal={modal} bar={<Btn kind="outline-secondary" block onClick={() => setSheet('leave')}>Leave the queue</Btn>}>
      {actErr && <Alert tone="danger" title={actErr} />}
      <Card t={t} state="waiting" onEdit={() => { setPax(t.party_size); setActErr(null); setSheet('pax') }} />
      <div className="qs-list"><div><Tile icon="people-fill" tone="gray" /><span className="flex-grow-1 fw-semibold">Groups ahead of you</span><span className="num">{t.groups_ahead}</span></div></div>
      <Alert tone="secondary" icon="phone" title="Keep this page open" text="It turns teal when it is your turn." />
      <div className="text-center"><Upd /></div>
    </CustomerPage>
  )
}
