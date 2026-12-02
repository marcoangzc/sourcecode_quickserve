// Board: staff → members (Search results, No match, Member detail, Redeem reward, Not enough points,
// Reward redeemed, Register, Duplicate phone) and owner → owner-members (Member detail, Edit member,
// Deactivate member, Deactivated member, Adjust points, Adjust points below zero). FR-MB-01..04.
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { get, patch, post } from '../../api/client'
import { useAuth } from '../../auth/AuthContext'
import DishPhoto from '../../components/DishPhoto'
import { ActBtn, Alert, Badge, Btn, Emp, Field, I, Kv, Modal, Tbl, Tile, rm } from '../../components/lib'
import { fmtInt } from '../../components/format'
import { useLoad, usePolling } from '../../components/usePolling'
import { StaffPage, useFrame, useStaffData } from '../../layout/frames'
import { idError } from '../../components/LoadError'

const R = { c: 'text-end' }
const signed = (n) => (n > 0 ? `+${fmtInt(n)}` : `−${fmtInt(-n)}`)

function MemberForm({ m, onClose, onDone }) {
  const nav = useNavigate()
  const [v, setV] = useState({ name: m?.name || '', phone: m?.phone || '', email: m?.email || '' })
  const [errs, setErrs] = useState({})
  const [dup, setDup] = useState(null)
  const { perms } = useStaffData()
  const set = (k) => (x) => { setV((s) => ({ ...s, [k]: x })); setErrs((e) => ({ ...e, [k]: undefined })); if (k === 'phone') setDup(null) }
  const save = async () => {
    try { const r = m ? await patch(`/api/members/${m.member_id}`, v) : await post('/api/members', v); onDone(r) }
    catch (e) { setErrs(e.fields || {}); if (e.status === 409 && e.memberId) setDup(e) }
  }
  return (
    <Modal title={m ? 'Edit member' : 'Register member'} w={440} sheet={!m} onClose={onClose}
      foot={<><Btn kind="outline-secondary" onClick={onClose}>Cancel</Btn><Btn onClick={save}>{m ? 'Save changes' : 'Register'}</Btn></>}>
      <Field label="Name" value={v.name} onChange={set('name')} err={errs.name} maxLength={80} />
      <Field label="Phone number" value={v.phone} onChange={set('phone')} type="tel" err={errs.phone} help={errs.phone ? '' : 'Malaysian mobile number'} />
      <Field label="Email (optional)" value={v.email} onChange={set('email')} type="email" err={errs.email} />
      {!m && Number(perms?.membership_fee) > 0 && <Alert tone="warning" title={`Membership fee ${rm(perms.membership_fee)}`}
        text="To charge it, add the member while taking payment (Pay › Member phone › Join) – it goes on the bill." />}
      {dup && <Btn kind="outline-primary" block onClick={() => { onClose(); nav(`/members/${dup.memberId}`) }}>Open {dup.memberName}</Btn>}
    </Modal>
  )
}

export function MemberSearch() {
  const [q, setQ] = useState('')
  const nav = useNavigate()
  const { data } = usePolling(() => (q.trim() ? get('/api/members', { q }) : get('/api/members')), [q], { interval: 30000 })
  const [reg, setReg] = useState(false)
  const frame = useFrame()
  return (
    // PC: the page head only; phone and counter tablet: the bottom bar (#63 keeps that, so it shows once)
    <StaffPage title="Members" act="Members" bar={frame !== 'pc' && <Btn block i="person-plus" onClick={() => setReg(true)}>Register a member</Btn>}
      head={<Btn i="person-plus" onClick={() => setReg(true)}>Register a member</Btn>}
      modal={reg && <MemberForm onClose={() => setReg(false)} onDone={(r) => { setReg(false); nav(`/members/${r.member.member_id}`) }} />}>
      <div className="d-flex gap-2 align-items-end"><Field value={q} onChange={setQ} aria="Search members by name or phone" pre={<I n="search" />} c="flex-grow-1" ph="Name or phone" /></div>
      {data && data.length > 0 && <>
        {q.trim() && <div className="small text-body-secondary">{data.length} {data.length === 1 ? 'member matches' : 'members match'} "{q.trim()}"</div>}
        <div className="qs-list">{data.map((m) => (
          <Link key={m.member_id} to={`/members/${m.member_id}`}><Tile icon="person-badge-fill" tone="tea" />
            <span className="flex-grow-1 min-w-0"><span className="d-block fw-semibold">{m.name}</span><span className="d-block small text-body-secondary">{m.phone}</span></span>
            {m.status === 'Inactive' ? <Badge tone="neutral">Inactive</Badge> : <Badge tone="tea">{fmtInt(m.points)} pts</Badge>}<I n="chevron-right" /></Link>))}</div></>}
      {data && data.length === 0 && <div className="card"><Emp icon="person-badge" title={`No member matches "${q.trim()}"`} text="Check the number or register them." /></div>}
    </StaffPage>
  )
}

function RedeemSheet({ m, onClose, onDone }) {
  const rewards = useLoad(() => get('/api/rewards', { member_id: m.member_id }))
  const grid = useLoad(() => get('/api/tables/status'))
  const tables = (grid.data?.areas || []).flatMap((a) => a.tables)
  const [pick, setPick] = useState(null)
  const [table, setTable] = useState('')
  const [err, setErr] = useState(null)
  const list = rewards.data || []
  const sel = list.find((r) => r.item_id === pick) || list.find((r) => r.affordable && r.is_available)
  const tbl = table || (tables.find((t) => t.status !== 'Free') || tables[0])?.table_id
  const go = async () => {
    try { onDone(await post(`/api/members/${m.member_id}/redeem`, { item_id: sel.item_id, table_id: Number(tbl) })) }
    catch (e) { setErr(e) }
  }
  const short = sel && !sel.affordable
  return (
    <Modal title={`Which reward for ${m.name.split(' ')[0]}?`} sheet onClose={onClose}
      foot={<><Btn kind="outline-secondary" onClick={onClose}>Cancel</Btn><Btn dis={!sel || short} onClick={go}>{sel && !short ? `Confirm · ${fmtInt(sel.cost)} pts` : 'Confirm'}</Btn></>}>
      {err ? <Alert tone="danger" title={err.message} text={err.hint} /> : <div className="small text-body-secondary">{fmtInt(m.points)} pts available</div>}
      <div className="d-flex flex-column gap-2">{list.map((r) => {
        const off = !r.affordable || !r.is_available
        return (
          <label key={r.item_id} className={`qs-opt${sel?.item_id === r.item_id ? ' on' : ''}${off ? ' qs-off' : ''}${err && sel?.item_id === r.item_id ? ' err' : ''}`}>
            {r.thumb_url ? <DishPhoto src={r.thumb_url} category={r.category} name={r.name} cls="qs-ph sm" /> : <Tile icon="gift-fill" tone="tea" size="sm" />}
            <span className="flex-grow-1 min-w-0"><span className="d-block fw-semibold">{r.name}</span>
              <span className={`d-block small ${r.affordable ? 'text-body-secondary' : 'fw-semibold'}`} style={r.affordable ? undefined : { color: '#664D03' }}>
                {!r.is_available ? 'Sold out today' : r.affordable ? `${fmtInt(r.cost)} pts` : `Need ${fmtInt(r.points_missing)} more points`}</span></span>
            <input className="form-check-input mt-0 flex-shrink-0" type="radio" name="rw" checked={sel?.item_id === r.item_id} disabled={off}
              aria-label={r.name} onChange={() => { setPick(r.item_id); setErr(null) }} /></label>)
      })}</div>
      <Field label="Add to table" value={tbl ? String(tbl) : ''} onChange={setTable} sel options={tables.map((t) => ({ value: String(t.table_id), label: `${t.label} · ${t.area}` }))} />
    </Modal>
  )
}

function AdjustSheet({ m, onClose, onDone }) {
  const [add, setAdd] = useState(true)
  const [pts, setPts] = useState('')
  const [reason, setReason] = useState('')
  const [errs, setErrs] = useState({})
  const n = Number(pts) || 0
  const after = m.points + (add ? n : -n)
  const bad = after < 0
  const go = async () => {
    try { onDone(await post(`/api/members/${m.member_id}/adjust-points`, { points: add ? n : -n, reason })) } catch (e) { setErrs(e.fields || {}) }
  }
  return (
    <Modal title={`Adjust points · ${m.name}`} w={460} onClose={onClose} foot={<><Btn kind="outline-secondary" onClick={onClose}>Cancel</Btn><Btn dis={bad || !n} onClick={go}>Save adjustment</Btn></>}>
      <div className="qs-chipset">
        <button type="button" className={`qs-chip${add ? ' on' : ''}`} aria-pressed={add} onClick={() => setAdd(true)}><I n="plus-lg" /> Add</button>
        <button type="button" className={`qs-chip${!add ? ' on' : ''}`} aria-pressed={!add} onClick={() => setAdd(false)}><I n="dash-lg" /> Remove</button></div>
      <Field label="Points" value={pts} onChange={(v) => { setPts(v.replace(/\D/g, '')); setErrs({}) }} type="number" suf="pts" err={bad ? "Balance can't go below 0." : errs.points} />
      <Field label="Reason (required)" value={reason} onChange={(v) => { setReason(v); setErrs({}) }} err={errs.reason} maxLength={70} />
      <div className="alert alert-secondary mb-0"><Kv a="Balance" b={<>{fmtInt(m.points)} → <b>{bad ? 'not allowed' : fmtInt(after)}</b></>} cls="fw-semibold" /></div>
    </Modal>
  )
}

export function MemberDetail() {
  const { id } = useParams()
  const { staff } = useAuth()
  const frame = useFrame()
  const { data: m, error: loadErr, reload } = useLoad(() => get(`/api/members/${id}`), [id])
  const [actErr, setActErr] = useState(null)
  const [modal, setModal] = useState(null)
  const [done, setDone] = useState(null)
  const close = () => setModal(null)
  const after = (msg) => { close(); setDone(msg); reload() }
  // a bad or unknown id says so instead of an empty page (#15)
  if (loadErr) return <StaffPage title="Member" act="Members"><Alert tone="danger" title={idError(loadErr, 'Member not found.').message} /><div><Btn kind="outline-secondary" i="arrow-left" onClick={() => history.back()}>Back</Btn></div></StaffPage>
  if (!m) return <StaffPage title="Member" act="Members" />
  const inactive = m.status !== 'Active'
  const owner = staff.role === 'Owner'
  const modals = {
    redeem: () => <RedeemSheet m={m} onClose={close} onDone={(r) => after(`${r.dish} added to ${r.table_label} · ${fmtInt(r.points)} points left`)} />,
    // a saved edit says so (#61): the server's "Member saved", in the page's success alert
    edit: () => <MemberForm m={{ ...m, phone: m.phone }} onClose={close} onDone={(r) => after(r?.message || 'Member saved')} />,
    deact: () => <Modal title={`Deactivate ${m.name}?`} w={420} onClose={close}
      foot={<><Btn kind="outline-secondary" onClick={close}>Keep active</Btn><ActBtn kind="danger" busy="Deactivating…" onClick={async () => { try { await post(`/api/members/${m.member_id}/deactivate`); after(null) } catch (e) { close(); setActErr(e.message) } }}>Deactivate</ActBtn></>}>
      <div>Points are kept but can't be used.</div></Modal>,
    adjust: () => <AdjustSheet m={m} onClose={close} onDone={() => after(null)} />,
  }
  const reactivate = async () => { try { await post(`/api/members/${m.member_id}/reactivate`); after(null) } catch (e) { setActErr(e.message) } }
  const topAlert = actErr ? <Alert tone="danger" title={actErr} /> : done && <Alert tone="primary" icon="check-circle-fill" title={done} />

  if (frame === 'pc') {
    return (
      <StaffPage title={m.name} act="Members" sub="Members › Member detail" upd={false} modal={modal && modals[modal]()}>
        {topAlert}
        <div className="d-flex gap-3 align-items-start"><div className="card flex-fill"><div className="card-body d-flex flex-column gap-2">
          <div className="d-flex align-items-center gap-3"><Tile icon="person-badge-fill" tone="tea" size="lg" />
            <div className="flex-grow-1"><div className="fs-5 fw-bold">{m.name}</div><div className="small text-body-secondary">Member since {m.since}</div></div>
            {inactive ? <Badge tone="neutral">Inactive</Badge> : <Badge tone="brand">Active</Badge>}</div>
          <Kv a={<span className="text-body-secondary">Phone</span>} b={m.phone} /><Kv a={<span className="text-body-secondary">Email</span>} b={m.email || '–'} />
          {owner && <div className="d-flex gap-2 mt-1"><Btn kind="outline-secondary" sm i="pencil" onClick={() => setModal('edit')}>Edit</Btn>
            {inactive ? <Btn kind="outline-secondary" sm onClick={reactivate}>Reactivate</Btn> : <Btn kind="outline-secondary" sm onClick={() => setModal('deact')}>Deactivate</Btn>}</div>}
        </div></div>
          <div className="card" style={{ width: 300 }}><div className="card-body d-flex flex-column gap-2"><div className="fw-semibold">Points balance</div>
            <div className="qs-mid">{fmtInt(m.points)}</div><Btn sm i="gift-fill" dis={inactive} onClick={() => setModal('redeem')}>Redeem reward</Btn>
            {owner && <Btn kind="outline-secondary" sm dis={inactive} onClick={() => setModal('adjust')}>Adjust points</Btn>}</div></div></div>
        {inactive && <Alert tone="secondary" icon="slash-circle" title={`Deactivated ${m.deactivated_at || ''}${m.deactivated_by ? ` by ${m.deactivated_by}` : ''}`} text="Points are kept." />}
        <h2 className="fs-6 mb-0">Points history</h2>
        <Tbl heads={['Date', 'What', 'Bill', { h: 'Points', ...R }, { h: 'Balance', ...R }]} rows={m.history.map((h, k) => ({ key: k,
          c: [h.date, h.what, h.bill || <span className="text-body-secondary">None</span>, <b>{signed(h.points)}</b>, fmtInt(h.after)] }))} />
      </StaffPage>
    )
  }
  return (
    <StaffPage title="Member" act="Members" bar={!inactive && <Btn lg block i="gift-fill" onClick={() => setModal('redeem')}>Redeem reward</Btn>} modal={modal && modals[modal]()}>
      {topAlert}
      {inactive && <Alert tone="secondary" icon="slash-circle" title="This membership is inactive" text="Ask the owner to reactivate it." />}
      <div className="card"><div className="card-body d-flex flex-column gap-2 p-3">
        <div className="d-flex align-items-center gap-3"><Tile icon="person-badge-fill" tone="tea" size="lg" /><div className="min-w-0">
          <div className="fs-5 fw-bold">{m.name}</div><div className="small text-body-secondary">Member since {m.since}</div></div></div>
        <Kv a={<span className="text-body-secondary">Phone</span>} b={m.phone} /><Kv a={<span className="text-body-secondary">Email</span>} b={m.email || '–'} /></div></div>
      <div className="card"><div className="card-body d-flex align-items-center justify-content-between p-3"><span className="fw-semibold">Points balance</span>
        <span className="qs-mid">{fmtInt(m.points)}</span></div></div>
      <section><h2 className="fs-6 mb-2">Points history</h2><div className="qs-list">{m.history.map((h, k) => (
        <div key={k}><span className="flex-grow-1 min-w-0"><span className="d-block fw-semibold">{h.what}</span>
          <span className="d-block small text-body-secondary">{h.date}{h.bill ? ` · ${h.bill}` : ''}</span></span>
          <span className="text-end"><span className="d-block fw-bold">{signed(h.points)}</span><span className="d-block small text-body-secondary">{fmtInt(h.after)}</span></span></div>))}
      </div></section>
    </StaffPage>
  )
}
