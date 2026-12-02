// Board: staff → queue-list (Several waiting, Remove a ticket, Removed can restore, Empty). FR-TB-06.
import { useState } from 'react'
import { get, post } from '../../api/client'
import { ActBtn, Alert, Badge, Btn, Emp, I, Modal, Tile, Upd } from '../../components/lib'
import { fmtAgo, fmtDur, fmtTime } from '../../components/format'
import { usePolling } from '../../components/usePolling'
import { StaffPage } from '../../layout/frames'

const REASONS = ['Left without telling us', 'Took two numbers', 'Asked to cancel', 'Other']

function Row({ t, onCall, onRemove, onNoShow, onSeat }) {
  const called = t.status === 'Called'
  const seen = t.page_closed ? ['gone', `Page closed ${fmtAgo(t.page_closed_min)}`]
    : t.here_min !== null ? ['here', `Said "I'm here" ${fmtAgo(t.here_min)}`] : ['', 'Page open']
  const wait = called ? `called ${fmtAgo(t.called_min)}` : `waiting ${fmtDur(t.waiting_min)}`
  return (
    <div className={`qs-qcard${called ? ' called' : ''}${t.page_closed ? ' gone' : ''}`}>
      <div className="d-flex align-items-center gap-3"><div className="qs-qno">{t.ticket_no}</div>
        <div className="flex-grow-1 min-w-0"><div className="fw-bold">{t.name}</div>
          <div className="small text-body-secondary"><I n="people-fill" /> {t.party_size} {t.party_size === 1 ? 'person' : 'people'}, {wait}</div></div>
        {called ? <Badge tone="solid">Called</Badge> : <Badge tone="wait">Waiting</Badge>}</div>
      <div className={`qs-seen ${seen[0]}`}><span className="pip" />{seen[1]}</div>
      <div className="d-flex gap-2">{called
        ? <><Btn kind="outline-secondary" c="flex-fill" onClick={onNoShow} aria-label={`No-show ${t.ticket_no}`}>No-show</Btn><Btn c="flex-fill" i="check-lg" onClick={onSeat} aria-label={`Seated ${t.ticket_no}`}>Seated</Btn></>
        : <><Btn kind="outline-secondary" onClick={onRemove} aria-label={`Remove ${t.ticket_no}`}>Remove</Btn><Btn kind="outline-primary" c="flex-fill" i="megaphone" onClick={onCall}>Call {t.ticket_no}</Btn></>}</div>
      {called && <div className="small text-body-secondary">Table held until {fmtTime(t.held_until)}</div>}
    </div>
  )
}

function RemoveSheet({ t, onClose, onDone, onFail }) {
  const [reason, setReason] = useState(t.page_closed ? REASONS[0] : REASONS[2])
  return (
    <Modal title={`Remove ${t.ticket_no} from the queue?`} sheet onClose={onClose}
      foot={<><Btn kind="outline-secondary" onClick={onClose}>Keep in queue</Btn><ActBtn kind="danger" busy="Removing…" onClick={async () => { try { await post(`/api/queue/${t.ticket_id}/remove`, { reason }); onDone() } catch (e) { onFail(e) } }}>Remove ticket</ActBtn></>}>
      <div>{t.name}, {t.party_size} {t.party_size === 1 ? 'person' : 'people'}.{t.page_closed ? ` Page closed ${fmtDur(t.page_closed_min)}.` : ''}</div>
      <fieldset><legend className="form-label">Reason</legend><div className="qs-chipset">
        {REASONS.map((r) => <button key={r} type="button" className={`qs-chip${r === reason ? ' on' : ''}`} aria-pressed={r === reason} onClick={() => setReason(r)}>{r}</button>)}</div></fieldset>
      <div className="small text-body-secondary">You can restore it for 15 min.</div>
    </Modal>
  )
}

export default function QueueList() {
  const { data, refresh } = usePolling(() => get('/api/queue'))
  const [sheet, setSheet] = useState(null)
  const [err, setErr] = useState(null)
  // e.g. 409 when another device already changed the ticket: say so and show the list as it is now (#15)
  const act = async (t, path) => { setErr(null); try { await post(`/api/queue/${t.ticket_id}/${path}`) } catch (e) { setErr(e.message) } refresh() }
  const tickets = data?.tickets || []
  const gone = tickets.filter((t) => t.page_closed)
  const n = tickets.length
  return (
    <StaffPage title="Queue" tab="Queue" act="Queue" modal={sheet && <RemoveSheet t={sheet} onClose={() => setSheet(null)} onDone={() => { setSheet(null); refresh() }} onFail={(e) => { setSheet(null); setErr(e.message); refresh() }} />}>
      {err && <Alert tone="danger" title={err} />}
      <div className="d-flex justify-content-between align-items-center"><div className="fw-medium">{n} {n === 1 ? 'group' : 'groups'}{n ? `, longest wait ${fmtDur(data.longest_wait_min)}` : ''}</div><Upd /></div>
      {gone.length > 0 && (
        <div className="alert alert-warning d-flex align-items-center gap-2 mb-0" role="status"><span className="qs-ai"><I n="eye-slash" /></span>
          <div className="flex-grow-1"><div className="fw-semibold">{gone.length} {gone.length === 1 ? 'group' : 'groups'} may have left</div>
            <div className="small">{gone.map((t) => t.ticket_no).join(', ')}'s page has been closed for {fmtDur(gone[0].page_closed_min)}.</div></div></div>)}
      {tickets.map((t) => <Row key={t.ticket_id} t={t} onCall={() => act(t, 'call')} onRemove={() => setSheet(t)} onNoShow={() => act(t, 'no-show')} onSeat={() => act(t, 'seat')} />)}
      {data && n === 0 && <div className="card"><Emp icon="people" title="No one is waiting" text="Tickets appear when customers scan the door QR." /></div>}
      {data?.removed.length > 0 && (
        <section><h2 className="fs-6 mb-2">Recently removed</h2><div className="qs-list">{data.removed.map((t) => (
          <div key={t.ticket_id}><Tile icon="people" tone="gray" /><span className="flex-grow-1"><span className="d-block fw-semibold">{t.ticket_no} {t.name}, {t.party_size} {t.party_size === 1 ? 'person' : 'people'}</span>
            <span className="d-block small text-body-secondary">Removed {fmtTime(t.closed_at)} · Restore by {fmtTime(t.restore_by)}</span></span>
            <Btn kind="outline-secondary" sm i="arrow-counterclockwise" onClick={() => act(t, 'restore')} aria-label={`Restore ${t.ticket_no}`}>Restore</Btn></div>))}</div></section>)}
    </StaffPage>
  )
}
