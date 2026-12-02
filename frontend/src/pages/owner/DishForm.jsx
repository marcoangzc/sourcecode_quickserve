// Board: owner → menu-management: Add dish, Uploading photo, Dish with photo, Photo not accepted,
// Validation errors. One page: photo and live preview on the left, details and recipe on the right.
// FR-MN-01 (add) / FR-MN-03 (edit). Only name, category and price are required.
import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate, useParams } from 'react-router-dom'
import { del, get, post, put } from '../../api/client'
import { Alert, Btn, Check, Field, I, IconBtn, Tile, rm } from '../../components/lib'
import { dishIcon } from '../../components/format'
import { isPhoto, mb, shrinkPhoto, uploadPhoto } from '../../components/photoResize'
import { useLoad } from '../../components/usePolling'
import { StaffPage } from '../../layout/frames'
import { idError } from '../../components/LoadError'

const UNIT = { piece: 'pcs', g: 'g', ml: 'ml' }
const and = (xs) => (xs.length <= 1 ? xs.join('') : `${xs.slice(0, -1).join(', ')} and ${xs[xs.length - 1]}`)

function PhotoCard({ photo, onPick, onCancel, onRemove }) {
  const choose = useRef(null)
  const take = useRef(null)
  const pick = (e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) onPick(f) }
  const inputs = <>
    <input ref={choose} type="file" accept="image/*" hidden onChange={pick} />
    <input ref={take} type="file" accept="image/*" capture="environment" hidden onChange={pick} /></>
  let inner
  if (photo.state === 'empty' || photo.state === 'error') {
    inner = <>
      <div className={`qs-drop${photo.state === 'error' ? ' err' : ''}`} onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => { e.preventDefault(); const f = e.dataTransfer.files?.[0]; if (f) onPick(f) }}>
        <Tile icon="camera" tone={photo.state === 'error' ? 'red' : 'c-blue'} size="lg" /><div className="fw-bold">Add a photo</div>
        <div className="small text-body-secondary">Drag, choose or take a photo.</div>
        <div className="d-flex gap-2"><Btn kind="outline-secondary" i="image" onClick={() => choose.current.click()}>Choose photo</Btn>
          <Btn kind="outline-secondary" i="camera" onClick={() => take.current.click()}>Take photo</Btn></div>
        <div className="small text-body-secondary">JPG, PNG or WebP. Square looks best.</div></div>
      {/* only a file the server or browser refuses is "not a photo"; a network or server failure says so (#52) */}
      {photo.state === 'error' && (photo.notPhoto !== false
        ? <Alert tone="danger" title={`${photo.name} is not a photo`} text="Choose a JPG, PNG or WebP image." />
        : <Alert tone="danger" title={`${photo.name} didn't upload`} text={/try again/i.test(photo.msg || '') ? photo.msg : `${photo.msg} Try again.`} />)}</>
  } else if (photo.state === 'uploading') {
    const pct = photo.total ? Math.round((photo.loaded / photo.total) * 100) : 0
    inner = <>
      <div className="qs-photo up"><img className="qs-img ok" src={photo.url} alt="" /></div>
      <div><div className="d-flex justify-content-between small fw-semibold"><span>Uploading {photo.name}</span>
        <span>{mb(photo.loaded || 0)} of {mb(photo.total || 0)}</span></div>
        <div className="qs-prog mt-2" role="progressbar" aria-valuenow={pct} aria-valuemin="0" aria-valuemax="100" aria-label="Upload progress"><i style={{ width: `${pct}%` }} /></div></div>
      <Btn kind="outline-secondary" block onClick={onCancel}>Cancel upload</Btn></>
  } else {
    inner = <>
      <div className="qs-photo"><img className="qs-img ok" src={photo.url} alt="" /></div>
      <div className="d-flex gap-2"><Btn kind="outline-secondary" c="flex-fill" i="arrow-repeat" onClick={() => choose.current.click()}>Replace photo</Btn>
        <Btn kind="outline-secondary" c="flex-fill" i="trash" onClick={onRemove}>Remove</Btn></div>
      {photo.from && <div className="small text-body-secondary">Shrunk from {mb(photo.from)} to {mb(photo.to)}.</div>}</>
  }
  return <div className="card"><div className="card-body d-flex flex-column gap-3">{inputs}
    <div><h2 className="fs-6">Photo <span className="fw-normal text-body-secondary">(optional)</span></h2></div>{inner}</div></div>
}

function Preview({ v, photo, catName }) {
  const withPhoto = photo.state === 'done' || photo.state === 'uploading'
  return (
    <div className="card"><div className="card-body d-flex flex-column gap-2"><h2 className="fs-6">How customers will see it</h2>
      <div className="qs-dishes" style={{ boxShadow: 'none', border: '1px solid var(--line)' }}><div className="qs-dish">
        {withPhoto ? <span className="qs-ph"><img className="qs-img ok" src={photo.url} alt="" /></span> : <Tile icon={dishIcon(catName, v.name)} tone="tea" />}
        <div className="flex-grow-1 min-w-0"><div className="nm">{v.name || <span className="text-body-secondary">Dish name</span>}
          {v.is_spicy && <> <span className="qs-spice" aria-label="Spicy"><I n="fire" /></span></>}</div>
          <div className="ds">{v.description}</div>
          <div className="mt justify-content-between"><span className="pr">{rm(Number(v.price) > 0 ? v.price : 0)}</span>
            <span className="qs-add" aria-hidden="true"><I n="plus-lg" /></span></div></div></div></div>
      {!withPhoto && <div className="small text-body-secondary">No photo: category icon shown.</div>}
    </div></div>
  )
}

export default function DishForm() {
  const { id } = useParams()
  const isNew = !id
  const nav = useNavigate()
  const cats = useLoad(() => get('/api/categories'))
  const ings = useLoad(() => get('/api/ingredients'))
  const item = useLoad(() => (isNew ? Promise.resolve(null) : get(`/api/menu-items/${id}`)), [id])
  const [v, setV] = useState({ name: '', category_id: '', price: '', description: '', reward_points: '', is_spicy: false, earns_points: true, is_available: true, recipe: [] })
  const [photo, setPhoto] = useState({ state: 'empty' })
  const [errs, setErrs] = useState({})
  const loc = useLocation()
  // came here right after creating the dish, whose photo did not upload (#52)
  const [summary, setSummary] = useState(() => (loc.state?.photoFailed
    ? { title: "Dish saved, but the photo didn't upload", text: 'Try again: choose the photo below.', tone: 'warning' } : null))
  const [busy, setBusy] = useState(false)
  const upload = useRef(null)
  // edit mode: the form appears only once the dish is copied into it, so it is never an empty editable
  // form with a default category and Save enabled (#61)
  const [ready, setReady] = useState(isNew)

  useEffect(() => {
    const d = item.data
    if (!d) return
    setV({ name: d.name, category_id: String(d.category_id), price: d.price, description: d.description || '', reward_points: d.reward_points ?? '',
      is_spicy: d.is_spicy, earns_points: d.earns_points ?? true, is_available: d.is_available, recipe: d.recipe.map((r) => ({ ingredient_id: String(r.ingredient_id), qty_used: r.qty_used })) })
    if (d.photo_url) setPhoto({ state: 'done', url: d.photo_url })
    setReady(true)
  }, [item.data])
  useEffect(() => { if (isNew && cats.data?.length && !v.category_id) setV((s) => ({ ...s, category_id: String(cats.data[0].category_id) })) }, [cats.data])  // eslint-disable-line

  const set = (k) => (x) => { setV((s) => ({ ...s, [k]: x })); setErrs((e) => ({ ...e, [k]: undefined })) }
  const setLine = (n, k) => (x) => { setV((s) => ({ ...s, recipe: s.recipe.map((r, i) => (i === n ? { ...r, [k]: x } : r)) })); setErrs((e) => ({ ...e, [`recipe.${n}.${k}`]: undefined })) }
  const ingName = (iid) => (ings.data || []).find((x) => String(x.ingredient_id) === String(iid))?.name
  const unitOf = (iid) => UNIT[(ings.data || []).find((x) => String(x.ingredient_id) === String(iid))?.unit] || ''
  const catName = (cats.data || []).find((c) => String(c.category_id) === v.category_id)?.name || ''

  // Existing dish: upload at once (the owner keeps typing). New dish: shrink now, upload after Save.
  const startUpload = (itemId, shrunk, url, name) => {
    setPhoto({ state: 'uploading', url, name, loaded: 0, total: shrunk.detail.size + shrunk.thumb.size, from: shrunk.from, to: shrunk.to })
    const u = uploadPhoto(itemId, shrunk, (loaded, total) => setPhoto((p) => ({ ...p, loaded, total })))
    upload.current = u
    // resolves to true when the photo is saved (the new-dish flow needs to know, #52)
    return u.promise.then(() => { setPhoto((p) => ({ ...p, state: 'done' })); return true })
      .catch((e) => {
        setPhoto(e.code === 'CANCELLED' ? { state: item.data?.photo_url ? 'done' : 'empty', url: item.data?.photo_url }
          : { state: 'error', name, notPhoto: e.status === 400 || e.status === 415, msg: e.message })
        return false
      })
  }
  const onPick = async (f) => {
    if (!isPhoto(f)) { setPhoto({ state: 'error', name: f.name }); return }
    let shrunk
    try { shrunk = await shrinkPhoto(f) } catch { setPhoto({ state: 'error', name: f.name }); return }
    const url = URL.createObjectURL(shrunk.detail)
    if (isNew) setPhoto({ state: 'done', url, name: f.name, shrunk, from: shrunk.from, to: shrunk.to })
    else startUpload(id, shrunk, url, f.name)
  }
  const onRemove = async () => {
    // also after a photo uploaded on this visit, which item.data does not know about yet (#21)
    if (!isNew && (item.data?.photo_url || photo.state === 'done')) {
      try { await del(`/api/menu-items/${id}/photo`) } catch (e) { setSummary({ title: e.message }); return }
    }
    setPhoto({ state: 'empty' })
  }

  const save = async () => {
    setBusy(true)
    const body = { name: v.name, category_id: v.category_id ? Number(v.category_id) : null, price: v.price, description: v.description,
      reward_points: v.reward_points === '' ? null : Number(v.reward_points), is_spicy: v.is_spicy, earns_points: v.earns_points, is_available: v.is_available,
      // a line left at "Choose…" is sent too, so the server flags it instead of dropping it (#21)
      recipe: v.recipe.map((r) => ({ ingredient_id: r.ingredient_id ? Number(r.ingredient_id) : null, qty_used: r.qty_used })) }
    try {
      const r = await (isNew ? post('/api/menu-items', body) : put(`/api/menu-items/${id}`, body))
      if (isNew && photo.shrunk && !(await startUpload(r.item.item_id, photo.shrunk, photo.url, photo.name))) {
        // the dish exists now: stay on its edit page and say the photo is missing (#52)
        setSummary({ title: "Dish saved, but the photo didn't upload", text: 'Try again: choose the photo below.', tone: 'warning' })
        nav(`/owner/menu/${r.item.item_id}`, { replace: true, state: { photoFailed: true } })
        return
      }
      nav('/owner/menu')
    } catch (e) {
      const f = e.fields || {}
      setErrs(f)
      // a field the owner filled in gets the server's own message ("A dish called Teh Tarik already exists."),
      // an empty one gets "Add a dish name." (#53)
      const filled = (k) => (k === 'name' ? v.name.trim() : k === 'price' ? String(v.price).trim() : k === 'category_id' ? v.category_id : '')
      const told = Object.keys(f).filter((k) => filled(k) || k === 'reward_points' || k === 'recipe' || /\.ingredient_id$/.test(k) && v.recipe[Number(k.split('.')[1])]?.ingredient_id).map((k) => f[k])
      const what = Object.keys(f).filter((k) => !told.includes(f[k])).map((k) => {
        if (k === 'name') return 'a dish name'
        if (k === 'price') return 'a price'
        if (k === 'category_id') return 'a category'
        const m = k.match(/^recipe\.(\d+)\.(\w+)/)
        if (m) return m[2] === 'qty_used' ? `${(ingName(v.recipe[Number(m[1])]?.ingredient_id) || 'ingredient').toLowerCase()} quantity` : 'an ingredient'
        return null
      }).filter(Boolean).map((x) => (x.startsWith('a ') || x.startsWith('an ') ? x : /^[aeiou]/.test(x) ? `an ${x}` : `a ${x}`))
      const n = Object.keys(f).length
      setSummary(n ? { title: `${n} ${n === 1 ? 'thing' : 'things'} to fix before saving`,
        text: [...told, what.length ? `Add ${and(what)}.` : ''].filter(Boolean).join(' ') || e.message }
        : { title: e.message })
    } finally { setBusy(false) }
  }

  if (!isNew && item.error) {                       // bad id or removed dish: no blank editable form (#15)
    return <StaffPage title="Edit dish" act="Menu" upd={false}><Alert tone="danger" title={idError(item.error, 'Dish not found.').message} />
      <div><Btn kind="outline-secondary" i="arrow-left" onClick={() => nav('/owner/menu')}>Back to menu</Btn></div></StaffPage>
  }
  if (!ready) {
    return (
      <StaffPage title="Edit dish" act="Menu" upd={false} sub="Menu ›"
        head={<><Btn kind="outline-secondary" onClick={() => nav('/owner/menu')}>Cancel</Btn><Btn i="check-lg" dis>Save dish</Btn></>}>
        <div className="text-body-secondary" role="status">Loading the dish…</div>
      </StaffPage>
    )
  }
  return (
    <StaffPage title={isNew ? 'Add dish' : 'Edit dish'} act="Menu" upd={false} sub={isNew ? 'Menu › New dish' : `Menu › ${item.data?.name || ''}`}
      head={<><Btn kind="outline-secondary" onClick={() => nav('/owner/menu')}>Cancel</Btn><Btn i="check-lg" onClick={save} dis={busy}>Save dish</Btn></>}>
      {summary && <Alert tone={summary.tone || 'danger'} title={summary.title} text={summary.text} />}
      <div className="qs-dishform">
        <div className="d-flex flex-column gap-3">
          <PhotoCard photo={photo} onPick={onPick} onCancel={() => upload.current?.cancel()} onRemove={onRemove} />
          <Preview v={v} photo={photo} catName={catName} /></div>
        <div className="d-flex flex-column gap-3">
          <div className="card"><div className="card-body d-flex flex-column gap-3"><h2 className="fs-6">Details</h2>
            <div className="d-flex gap-3 align-items-start">
              <Field label="Dish name" value={v.name} onChange={set('name')} ph="For example Nasi Goreng Ayam" c="flex-fill" err={errs.name} maxLength={80} />
              <Field label="Category" value={v.category_id} onChange={set('category_id')} sel c="flex-fill" err={errs.category_id}
                options={(cats.data || []).map((c) => ({ value: String(c.category_id), label: c.name }))} /></div>
            <div className="d-flex gap-3 align-items-start">
              <div style={{ width: 200 }}><Field label="Price" value={v.price} onChange={set('price')} pre="RM" ph="0.00" inputMode="decimal" err={errs.price} /></div>
              <div className="flex-fill"><Field label="Description (shown to customers)" value={v.description} onChange={set('description')}
                ph="What is in it, in one line" err={errs.description} maxLength={200} /></div></div>
            <div style={{ maxWidth: 320 }}><Field label="Reward points cost (optional)" value={v.reward_points} onChange={set('reward_points')} ph="For example 200"
              suf="pts" type="number" err={errs.reward_points} help={errs.reward_points ? '' : 'Members can exchange points for it'} /></div>
            <div className="d-flex flex-wrap gap-4"><Check label="Spicy (shows a fire icon)" on={v.is_spicy} onChange={set('is_spicy')} />
              <Check label="Earns points (members get points when they buy it)" on={v.earns_points} onChange={set('earns_points')} />
              {isNew && <Check label="Available as soon as it is saved" on={v.is_available} onChange={set('is_available')} />}</div>
            <div className="small text-body-secondary">Best seller: top 5 by quantity, last 30 days</div>
          </div></div>
          <div className="card"><div className="card-body d-flex flex-column gap-3">
            <div><h2 className="fs-6">Recipe for one serving</h2><div className="small text-body-secondary">Deducted from stock for each serving ordered.</div></div>
            {errs.recipe && <div className="invalid-feedback d-block">{errs.recipe}</div>}
            {v.recipe.length === 0 ? <div className="qs-note"><I n="info-circle" /><span>No ingredients. Stock will not change.</span></div>
              : v.recipe.map((r, n) => (
                <div key={n} className="d-flex gap-2 align-items-start">
                  <div className="flex-grow-1"><Field value={r.ingredient_id} onChange={setLine(n, 'ingredient_id')} sel aria="Ingredient" err={errs[`recipe.${n}.ingredient_id`]}
                    options={[{ value: '', label: 'Choose…', disabled: true }, ...(ings.data || []).map((x) => ({ value: String(x.ingredient_id), label: x.name }))]} /></div>
                  <div style={{ width: 150 }}><Field value={r.qty_used} onChange={setLine(n, 'qty_used')} suf={unitOf(r.ingredient_id) || ' '} inputMode="decimal"
                    aria={`Quantity of ${ingName(r.ingredient_id) || 'ingredient'}`} err={errs[`recipe.${n}.qty_used`]} /></div>
                  <IconBtn icon="trash" label={`Remove ${ingName(r.ingredient_id) || 'ingredient'}`} onClick={() => setV((s) => ({ ...s, recipe: s.recipe.filter((_, i) => i !== n) }))} />
                </div>))}
            <div><Btn kind="outline-primary" sm i="plus-lg" onClick={() => setV((s) => ({ ...s, recipe: [...s.recipe, { ingredient_id: '', qty_used: '' }] }))}>Add ingredient</Btn></div>
          </div></div>
        </div>
      </div>
    </StaffPage>
  )
}
