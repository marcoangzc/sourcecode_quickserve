// Board: staff → staff-menu: Dishes without photos, Check the photo, Photo added, Sent for approval,
// Photos turned off. Cashiers can search the menu but change only photos (FR-MN-03).
import { useEffect, useRef, useState } from 'react'
import { api, get } from '../../api/client'
import DishPhoto from '../../components/DishPhoto'
import { Alert, Badge, Btn, I, IconBtn, rm, useToast } from '../../components/lib'
import { shrinkPhoto, uploadPhoto, isPhoto } from '../../components/photoResize'
import { useLoad } from '../../components/usePolling'
import { StaffPage, useStaffData } from '../../layout/frames'
import { useAuth } from '../../auth/AuthContext'

// "Check the photo": the square shows what goes on the menu; drag to move the dish inside it.
function CheckPhoto({ shot, dish, onUse, onRetake, busy, err }) {
  const [pos, setPos] = useState({ x: 0.5, y: 0.5 })
  const drag = useRef(null)
  const box = useRef(null)
  // the square ends above the Use this photo / Retake bar, whatever is shown above it (a banner, an
  // error), so it can always be dragged from its centre (#52, N5 QA run 2026-11-26)
  const [side, setSide] = useState(null)
  useEffect(() => {
    const fit = () => {
      const el = box.current
      const bar = document.querySelector('.dev.app > .qs-bar')
      if (!el || !bar) return
      const room = bar.getBoundingClientRect().top - el.getBoundingClientRect().top - 12
      const full = el.parentElement.clientWidth - 32
      setSide(Math.max(160, Math.min(full, room)))
    }
    fit()
    const ro = new ResizeObserver(fit); ro.observe(document.body)
    window.addEventListener('resize', fit)
    return () => { ro.disconnect(); window.removeEventListener('resize', fit) }
  }, [err])
  const move = (e) => {
    if (!drag.current) return
    const r = box.current.getBoundingClientRect()
    const dx = (e.clientX - drag.current.x) / r.width
    const dy = (e.clientY - drag.current.y) / r.height
    drag.current = { x: e.clientX, y: e.clientY }
    setPos((p) => ({ x: Math.min(1, Math.max(0, p.x - dx)), y: Math.min(1, Math.max(0, p.y - dy)) }))
  }
  return (
    <StaffPage title="New photo" bar={<><Btn lg block i="check-lg" dis={busy} onClick={() => onUse(pos)}>Use this photo</Btn>
      <Btn kind="outline-secondary" block i="camera" onClick={onRetake}>Retake</Btn></>}>
      {/* the reason already says what to do; "Try again." only when it doesn't (N4, QA run 2026-11-26) */}
      {err && <Alert tone="danger" title="The photo didn't upload" text={/try again/i.test(err) ? err : `${err} Try again.`} />}
      <div className="qs-photo qs-photo-check" ref={box} style={{ touchAction: 'none', cursor: 'grab', ...(side ? { width: side, alignSelf: 'center' } : {}) }}
        onPointerDown={(e) => { drag.current = { x: e.clientX, y: e.clientY }; e.currentTarget.setPointerCapture(e.pointerId) }}
        onPointerMove={move} onPointerUp={() => { drag.current = null }}>
        <img className="qs-img ok" src={shot.url} alt={`New photo of ${dish.name}`} draggable={false}
          style={{ objectPosition: `${pos.x * 100}% ${pos.y * 100}%` }} /></div>
      <div className="fw-bold">{dish.name}</div>
      <ul className="list-unstyled d-flex flex-column gap-2 mb-0 small">
        <li className="d-flex gap-2"><I n="check-circle-fill" c="text-primary" />Whole plate inside the square</li>
        <li className="d-flex gap-2"><I n="check-circle-fill" c="text-primary" />Daylight or bright light, no flash</li>
        <li className="d-flex gap-2"><I n="check-circle-fill" c="text-primary" />Shot from above, plain table behind</li></ul>
    </StaffPage>
  )
}

export default function CashierMenu() {
  const { staff } = useAuth()
  const { perms } = useStaffData()
  const { data, reload } = useLoad(() => get('/api/menu-items'))
  const [q, setQ] = useState('')
  const [filter, setFilter] = useState(0)          // 0 All, 1 No photo, 2 Unavailable
  const [shot, setShot] = useState(null)           // { file, url, dish }
  const [busy, setBusy] = useState(false)
  const [fresh, setFresh] = useState(null)         // item_id just added
  const [sent, setSent] = useState(null)           // approver name
  const [err, setErr] = useState(null)
  const [toast, show] = useToast()
  const camera = useRef(null)
  const forDish = useRef(null)
  const can = staff.role === 'Owner' || perms?.cashier_photos !== false
  const all = data || []
  const counts = [all.length, all.filter((m) => !m.photo_url).length, all.filter((m) => !m.is_available).length]
  const shown = all.filter((m) => (filter !== 1 || !m.photo_url) && (filter !== 2 || !m.is_available)
    && (!q || m.name.toLowerCase().includes(q.trim().toLowerCase())))

  const open = (m) => { forDish.current = m; camera.current.click() }
  const picked = (e) => {
    const f = e.target.files?.[0]; e.target.value = ''
    if (!f) return
    if (!isPhoto(f)) { setErr('Only JPG, PNG or WebP photos'); return }
    setErr(null)
    setShot({ file: f, url: URL.createObjectURL(f), dish: forDish.current })
  }
  const use = async (pos) => {
    setBusy(true); setErr(null)
    try {
      const r = await uploadPhoto(shot.dish.item_id, await shrinkPhoto(shot.file, pos)).promise
      const d = shot.dish
      setShot(null); reload()
      if (r.photo_status === 'Pending') { setSent(r.approver); setFresh(null) } else {
        setSent(null); setFresh(d.item_id)
        show(`Photo added to ${d.name.replace(/\s*\(.*\)$/, '')}`, { seconds: r.undo_seconds, undo: async () => {
          try { await api(`/api/menu-items/${d.item_id}/photo`, { method: 'DELETE', query: { undo_token: r.undo_token } }) }
          catch (x) { setErr(x.message) }      // #15
          setFresh(null); reload()
        } })
      }
    } catch (x) {           // shown on the photo screen, which stays open so the cashier can try again (#15, #52)
      setErr(x.status === 400 || x.status === 415 ? `${shot.file.name} is not a photo. Choose a JPG, PNG or WebP image.` : x.message)
    } finally { setBusy(false) }
  }

  const input = <input ref={camera} type="file" accept="image/*" capture="environment" hidden onChange={picked} />
  if (shot) return <>{input}<CheckPhoto shot={shot} dish={shot.dish} busy={busy} err={err} onUse={use} onRetake={() => camera.current.click()} /></>

  return (
    <StaffPage title="Menu" act="Menu">
      {input}
      <div className="qs-search"><I n="search" /><input placeholder="Search dishes" aria-label="Search dishes" value={q} onChange={(e) => setQ(e.target.value)} /></div>
      <div className="qs-chipset">{['All', 'No photo', 'Unavailable'].map((l, j) => (
        <button key={l} type="button" className={`qs-chip${j === filter ? ' on' : ''}`} aria-pressed={j === filter} onClick={() => setFilter(j)}>{l} {counts[j]}</button>))}</div>
      <div className="qs-dishes">
        {shown.map((m) => (
          <div key={m.item_id} className="qs-dish">
            <DishPhoto src={m.thumb_url} category={m.category} name={m.name} />
            <div className="flex-grow-1 min-w-0"><div className="nm">{m.name}</div><div className="ds">{m.category}, {rm(m.price)}</div>
              {m.photo_status === 'Pending' ? <div className="mt"><Badge tone="wait">Awaiting approval</Badge></div>
                : fresh === m.item_id ? <div className="mt"><Badge tone="brand">Photo added</Badge></div> : null}
              {can && !m.photo_url && m.photo_status !== 'Pending' && <div className="mt"><Btn kind="outline-secondary" sm i="camera" onClick={() => open(m)}>Add photo</Btn></div>}</div>
            {can && m.photo_url && <IconBtn icon="camera" label={`Replace the photo of ${m.name}`} onClick={() => open(m)} />}
          </div>
        ))}
        {all.length > 0 && shown.length === 0 && <div className="text-center text-body-secondary py-4">No dishes found</div>}
      </div>
      {can && !fresh && <div className="small text-body-secondary">You can change dish photos only.</div>}
      {sent && <Alert tone="warning" icon="hourglass-split" title={`Sent to ${sent} for approval`} text="Shown to customers once approved." />}
      {!can && <Alert tone="secondary" icon="lock" text="Only the owner can change photos now." />}
      {err && <Alert tone="danger" title={err} />}
      {toast(true)}
    </StaffPage>
  )
}
