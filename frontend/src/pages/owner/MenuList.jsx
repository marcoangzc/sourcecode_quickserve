// Board: owner → menu-management: Dish list, Photo to approve, Cannot remove. FR-MN-01..04.
import { useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { del, get, patch, post, put } from '../../api/client'
import DishPhoto from '../../components/DishPhoto'
import { ActBtn, Alert, Badge, Btn, Field, I, IconBtn, Modal, Tbl, Toggle, rm } from '../../components/lib'
import { fmtInt, fmtWhen } from '../../components/format'
import { isPhoto, shrinkPhoto, uploadPhoto } from '../../components/photoResize'
import { useLoad } from '../../components/usePolling'
import { StaffPage } from '../../layout/frames'

const R = { c: 'text-end' }

function Approve({ m, onClose, onDone }) {
  const [rejecting, setRejecting] = useState(false)
  const [reason, setReason] = useState('')
  const [err, setErr] = useState(null)
  const approve = async () => { try { await post(`/api/menu-items/${m.item_id}/photo/approve`); onDone() } catch (e) { setErr(e.message) } }
  const reject = async () => {
    if (!rejecting) { setRejecting(true); return }
    try { await post(`/api/menu-items/${m.item_id}/photo/reject`, { reason }); onDone() } catch (e) { setErr(e.fields?.reason || e.message) }
  }
  const when = fmtWhen(m.pending_at).replace('Today, ', 'today ')
  return (
    <Modal title={`New photo for ${m.name}`} w={560} onClose={onClose}
      foot={<><Btn kind="outline-secondary" onClick={reject}>Reject</Btn><Btn i="check-lg" onClick={approve}>Approve and show on menu</Btn></>}>
      <div className="small text-body-secondary">From {m.pending_by}, {when}</div>
      <div className="d-flex gap-3">
        <div className="flex-fill d-flex flex-column gap-2"><div className="fw-semibold">Now on the menu</div>
          {m.photo_url ? <span className="qs-photo"><img className="qs-img ok" src={m.photo_url} alt={`Photo of ${m.name}`} /></span>
            : <div className="qs-photo d-flex align-items-center justify-content-center"><DishPhoto category={m.category} name={m.name} size="xl" /></div>}
          <div className="small text-body-secondary">{m.photo_url ? 'Current photo' : 'No photo, category icon'}</div></div>
        <div className="flex-fill d-flex flex-column gap-2"><div className="fw-semibold">New photo</div>
          <span className="qs-photo"><img className="qs-img ok" src={m.pending_photo_url} alt={`New photo of ${m.name}`} /></span>
          <div className="small text-body-secondary">Already shrunk</div></div>
      </div>
      {rejecting && <Field label="Reason for the cashier" value={reason} onChange={(v) => { setReason(v); setErr(null) }} err={err} maxLength={100} />}
    </Modal>
  )
}

function Categories({ cats, onClose, onChanged }) {
  const [name, setName] = useState('')
  const [edit, setEdit] = useState({})
  const [errs, setErrs] = useState({})
  const add = async () => {
    try { await post('/api/categories', { name }); setName(''); onChanged() } catch (e) { setErrs({ new: e.fields?.name || e.message }) }
  }
  const rename = async (c) => {
    try { await patch(`/api/categories/${c.category_id}`, { name: edit[c.category_id] }); onChanged() }
    catch (e) { setErrs({ [c.category_id]: e.fields?.name || e.message }) }
  }
  return (
    <Modal title="Manage categories" w={440} onClose={onClose} foot={<Btn onClick={onClose}>Close</Btn>}>
      {cats.map((c) => (
        <div key={c.category_id} className="d-flex gap-2 align-items-start">
          <Field value={edit[c.category_id] ?? c.name} onChange={(v) => setEdit((s) => ({ ...s, [c.category_id]: v }))} aria={`Name of ${c.name}`}
            err={errs[c.category_id]} c="flex-grow-1" />
          <Btn kind="outline-secondary" aria-label={`Rename ${c.name}`} onClick={() => rename(c)} dis={(edit[c.category_id] ?? c.name) === c.name}>Rename</Btn></div>
      ))}
      <div className="d-flex gap-2 align-items-start">
        <Field value={name} onChange={(v) => { setName(v); setErrs({}) }} ph="New category" aria="New category" err={errs.new} c="flex-grow-1" />
        <Btn kind="outline-primary" i="plus-lg" onClick={add}>Add</Btn></div>
    </Modal>
  )
}

export default function MenuList() {
  const nav = useNavigate()
  const cats = useLoad(() => get('/api/categories'))
  const { data, reload } = useLoad(() => get('/api/menu-items'))
  const [cat, setCat] = useState('')
  const [q, setQ] = useState('')
  const [noPhoto, setNoPhoto] = useState(false)
  const [modal, setModal] = useState(null)
  const [err, setErr] = useState(null)
  const file = useRef(null)
  const pickFor = useRef(null)
  const all = data || []
  const pending = all.filter((m) => m.photo_status === 'Pending')
  const shown = all.filter((m) => (!cat || String(m.category_id) === cat) && (!noPhoto || !m.photo_url)
    && (!q || m.name.toLowerCase().includes(q.trim().toLowerCase())))
  const close = () => setModal(null)

  const setAvail = async (m, on) => {
    setErr(null)
    try { await put('/api/menu-items/availability', { items: [{ item_id: m.item_id, is_available: on }] }) } catch (e) { setErr(e.message) }   // #15
    reload()
  }
  const remove = async (m) => {
    try { await del(`/api/menu-items/${m.item_id}`); close(); reload() } catch (e) { setModal({ kind: 'blocked', m, err: e }) }
  }
  const addPhoto = async (e) => {
    const f = e.target.files?.[0]; e.target.value = ''
    if (!f || !pickFor.current) return
    if (!isPhoto(f)) { setErr(`${f.name} is not a photo. Choose a JPG, PNG or WebP image.`); return }
    setErr(null)
    try { await uploadPhoto(pickFor.current.item_id, await shrinkPhoto(f)).promise; reload() } catch (x) { setErr(x.message) }
  }

  const modals = {
    approve: () => <Approve m={modal.m} onClose={close} onDone={() => { close(); reload() }} />,
    cats: () => <Categories cats={cats.data || []} onClose={close} onChanged={() => { cats.reload(); reload() }} />,
    remove: () => (
      <Modal title={`Remove ${modal.m.name}?`} w={460} onClose={close}
        foot={<><Btn kind="outline-secondary" onClick={close}>Cancel</Btn><ActBtn kind="danger" busy="Removing…" onClick={() => remove(modal.m)}>Remove</ActBtn></>}>
        <div>Customers will no longer see it.</div></Modal>),
    blocked: () => (
      <Modal title={`${modal.m.name} cannot be removed`} w={460} onClose={close} foot={<Btn onClick={close}>Close</Btn>}>
        <Alert tone="danger" title={modal.err.message} text={modal.err.hint} /></Modal>),
  }
  const unavailable = all.filter((m) => !m.is_available).length

  return (
    <StaffPage title="Menu" act="Menu" head={<Btn i="plus-lg" onClick={() => nav('/owner/menu/new')}>Add dish</Btn>}
      modal={modal && modals[modal.kind]()}>
      <input ref={file} type="file" accept="image/*" hidden onChange={addPhoto} />
      {pending.map((m) => (
        <button key={m.item_id} type="button" className="border-0 p-0 bg-transparent text-start" onClick={() => setModal({ kind: 'approve', m })}>
          <Alert tone="warning" icon="hourglass-split" title={`${pending.length} ${pending.length === 1 ? 'photo' : 'photos'} waiting for approval`}
            text={`${m.name}, from ${m.pending_by}`} /></button>
      )).slice(0, 1)}
      {err && <Alert tone="danger" title={err} />}
      <div className="qs-toolbar">
        <div style={{ width: 180 }}><Field value={cat} onChange={setCat} sel aria="All categories"
          options={[{ value: '', label: 'All categories' }, ...(cats.data || []).map((c) => ({ value: String(c.category_id), label: c.name }))]} /></div>
        <div style={{ width: 280 }}><Field value={q} onChange={setQ} ph="Search dishes" pre={<I n="search" />} aria="Search dishes" /></div>
        <button type="button" className={`qs-chip${noPhoto ? ' on' : ''}`} aria-pressed={noPhoto} onClick={() => setNoPhoto((x) => !x)}>
          <I n="camera" /> No photo <span className="badge qs-b-neutral">{all.filter((m) => !m.photo_url).length}</span></button>
        <Btn kind="link" onClick={() => setModal({ kind: 'cats' })}>Manage categories</Btn>
        <div className="ms-auto small text-body-secondary">{all.length} dishes, {unavailable} unavailable</div>
      </div>
      <div className="small text-body-secondary"><I n="star-fill" /> Best seller: top 5 by quantity, last 30 days</div>
      <Tbl heads={[{ h: 'Photo' }, 'Dish', 'Category', { h: 'Price', ...R }, 'Recipe', 'Availability', { h: '', ...R }]} rows={shown.map((m) => ({ key: m.item_id, c: [
        m.photo_url ? <span className="qs-ph sm"><img className="qs-img ok" src={m.thumb_url} alt={`Photo of ${m.name}`} loading="lazy" /></span>
          : <button type="button" className="qs-ph-add" aria-label={`Add a photo of ${m.name}`} onClick={() => { pickFor.current = m; file.current.click() }}><I n="camera" /><span>Add photo</span></button>,
        <><b>{m.name}</b>{m.is_best_seller && <> <Badge tone="brand">Best seller</Badge></>}
          {m.reward_points && <> <Badge tone="tea"><I n="gift-fill" /> Reward · {fmtInt(m.reward_points)} pts</Badge></>}</>,
        m.category, rm(m.price),
        <span className="text-body-secondary">{m.recipe_count ? `${m.recipe_count} ${m.recipe_count === 1 ? 'ingredient' : 'ingredients'}` : 'No recipe yet'}</span>,
        <div className="d-flex align-items-center gap-2"><Toggle label={`Available: ${m.name}`} on={m.is_available} onChange={(v) => setAvail(m, v)} />
          <span>{m.is_available ? 'Available' : 'Unavailable'}</span></div>,
        <div className="d-flex gap-2 justify-content-end"><IconBtn icon="pencil" label={`Edit ${m.name}`} onClick={() => nav(`/owner/menu/${m.item_id}`)} />
          <IconBtn icon="trash" label={`Remove ${m.name}`} onClick={() => setModal({ kind: 'remove', m })} /></div>] }))} empty={all.length ? "No dishes found" : null} />
    </StaffPage>
  )
}
