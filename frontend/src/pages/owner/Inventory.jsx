// Board: owner → inventory (Stock list, Stock-in, Stock-take adjust, Ingredient history, Add ingredient,
// Duplicate ingredient, Invalid minimum level, Cannot remove). FR-IN-01..04.
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { del, get, post } from '../../api/client'
import WasteSheet from '../../components/WasteSheet'
import { ActBtn, Alert, Badge, Btn, Field, I, IconBtn, Kv, Modal, Tabs, Tbl, Tile, useToast } from '../../components/lib'
import { fmtQty, fmtTime, fmtWhen } from '../../components/format'
import { useLoad } from '../../components/usePolling'
import { StaffPage, useStaffData } from '../../layout/frames'

const R = { c: 'text-end' }
const U = { piece: 'pcs', g: 'g', ml: 'ml' }
const TAKE = ['Spoiled', 'Dropped or wasted', 'Counting error', 'Other']

function Stat({ icon, tone, label, value, sub }) {
  return <div className="qs-stat"><Tile icon={icon} tone={tone} size="lg" /><div className="min-w-0"><span>{label}</span><b>{value}</b><span>{sub}</span></div></div>
}

function StockIn({ i, onClose, onDone }) {
  const [q, setQ] = useState('')
  const [note, setNote] = useState('')
  const [errs, setErrs] = useState({})
  const after = Number(i.current_stock) + (Number(q) || 0)
  const save = async () => { try { await post(`/api/ingredients/${i.ingredient_id}/stock-in`, { quantity: q, note }); onDone() } catch (e) { setErrs(e.fields || {}) } }
  return (
    <Modal title={`Stock in · ${i.name}`} w={440} onClose={onClose} foot={<><Btn kind="outline-secondary" onClick={onClose}>Cancel</Btn><Btn onClick={save}>Add to stock</Btn></>}>
      <div className="small text-body-secondary">In stock now: {fmtQty(i.current_stock, i.unit)} · minimum {fmtQty(i.min_level, i.unit)}</div>
      <Field label="Quantity received" value={q} onChange={(v) => { setQ(v); setErrs({}) }} suf={U[i.unit]} inputMode="decimal" err={errs.quantity} />
      <Field label="Supplier or note (optional)" value={note} onChange={setNote} maxLength={80} err={errs.note} />
      <div className="alert alert-primary mb-0"><Kv a="New stock level" b={fmtQty(after, i.unit)} cls="fw-semibold" /></div>
    </Modal>
  )
}

function StockTake({ i, onClose, onDone }) {
  const [c, setC] = useState('')
  const [reason, setReason] = useState(TAKE[0])
  const [errs, setErrs] = useState({})
  const diff = c === '' ? null : Number(c) - Number(i.current_stock)
  const save = async () => { try { await post(`/api/ingredients/${i.ingredient_id}/stock-take`, { counted: c, reason }); onDone() } catch (e) { setErrs(e.fields || {}) } }
  return (
    <Modal title={`Stock-take · ${i.name}`} w={440} onClose={onClose} foot={<><Btn kind="outline-secondary" onClick={onClose}>Cancel</Btn><Btn onClick={save}>Save count</Btn></>}>
      <div className="small text-body-secondary">Expected {fmtQty(i.current_stock, i.unit)}. Enter your count.</div>
      <Field label="Counted quantity" value={c} onChange={(v) => { setC(v); setErrs({}) }} suf={U[i.unit]} inputMode="decimal" err={errs.counted} />
      <Field label="Reason" value={reason} onChange={setReason} sel options={TAKE.map((t) => ({ value: t, label: t }))} />
      <div className="alert alert-secondary mb-0"><Kv a="Adjustment" b={diff === null ? '–' : `${diff > 0 ? '+' : diff < 0 ? '−' : ''}${fmtQty(Math.abs(diff), i.unit)}`} cls="fw-semibold" />
        <div className="small">Recorded with your name and the time.</div></div>
    </Modal>
  )
}

function History({ i, onClose }) {
  const nav = useNavigate()
  const { data: h } = useLoad(() => get(`/api/ingredients/${i.ingredient_id}/history`))
  const when = (l) => (l.until ? `${fmtTime(l.at)} to ${fmtTime(l.until)}` : fmtTime(l.at))
  const reasons = h ? Object.entries(h.waste.by_reason).map(([k, v]) => `${k} ${v}`).join(', ') : ''
  const signed = (c) => (c.startsWith('-') ? `−${c.slice(1)}` : c)
  return (
    <Modal title={`${i.name} · stock history, today`} w={900} onClose={onClose}
      foot={<><Btn kind="outline-secondary" onClick={onClose}>Close</Btn>
        {h?.tip && <Btn onClick={() => nav(`/owner/menu/${h.tip.item_id}`)}>Edit {h.tip.dish} recipe</Btn>}</>}>
      {h && <>
        <div className="d-flex gap-3">
          <Stat icon="clipboard2-check" label="Used by recipes" value={fmtQty(h.used.quantity, i.unit)} sub={`${h.used.orders} confirmed ${h.used.orders === 1 ? 'order' : 'orders'}`} />
          <Stat icon="clipboard-minus" tone="c-orange" label="Recorded waste" value={fmtQty(h.waste.quantity, i.unit)} sub={reasons || 'None today'} />
          <Stat icon="question-circle" tone="wait" label="Not explained" value={fmtQty(h.unexplained, i.unit)} sub="From stock-take counts" /></div>
        <div className="qs-ledger"><Tbl heads={['Time', 'What happened', 'By', { h: 'Change', c: 'text-end' }, { h: 'Stock after', c: 'text-end' }]}
          rows={h.lines.map((l, k) => ({ key: k, cls: l.kind === 'Waste' ? 'table-warning' : '',
            c: [when(l), l.what, l.by, <span className={l.change ? 'fw-bold' : ''}>{signed(l.change)}</span>, l.after] }))} /></div>
        {h.tip && <Alert tone="warning" icon="lightbulb" title={`${h.tip.dish} often uses extra ${i.name.toLowerCase()}`} text={`${h.tip.times} times this week. Update the recipe?`} />}
      </>}
    </Modal>
  )
}

function AddIngredient({ onClose, onDone }) {
  const [v, setV] = useState({ name: '', unit: 'g', min_level: '' })
  const [errs, setErrs] = useState({})
  const set = (k) => (x) => { setV((s) => ({ ...s, [k]: x })); setErrs((e) => ({ ...e, [k]: undefined })) }
  const save = async () => { try { await post('/api/ingredients', { ...v, min_level: v.min_level === '' ? 0 : v.min_level }); onDone() } catch (e) { setErrs(e.fields || {}) } }
  return (
    <Modal title="Add ingredient" w={440} onClose={onClose} foot={<><Btn kind="outline-secondary" onClick={onClose}>Cancel</Btn><Btn onClick={save}>Add ingredient</Btn></>}>
      <Field label="Name" value={v.name} onChange={set('name')} err={errs.name} maxLength={60} />
      <fieldset><legend className="form-label">Unit</legend><div className="qs-chipset">
        {['g', 'ml', 'piece'].map((u) => <button key={u} type="button" className={`qs-chip${v.unit === u ? ' on' : ''}`} aria-pressed={v.unit === u} onClick={() => set('unit')(u)}>{u}</button>)}
      </div></fieldset>
      <Field label="Minimum level" value={v.min_level} onChange={set('min_level')} suf={U[v.unit]} type="number" err={errs.min_level}
        help={errs.min_level ? '' : 'Alert when stock drops below this'} />
    </Modal>
  )
}

export default function Inventory() {
  const [tab, setTab] = useState(0)
  const [q, setQ] = useState('')
  const { data, reload } = useLoad(() => get('/api/ingredients/overview', { q, low: tab === 1 || undefined }), [q, tab])
  const { refreshLow } = useStaffData()
  const [modal, setModal] = useState(null)
  const [toast, show] = useToast()
  const close = () => setModal(null)
  const done = (msg) => () => { close(); reload(); refreshLow(); if (msg) show(msg) }
  const remove = async (i) => { try { await del(`/api/ingredients/${i.ingredient_id}`); done(`${i.name} removed`)() } catch (e) { setModal({ kind: 'blocked', i, e }) } }
  const last = data?.last_stock_in
  const modals = {
    in: () => <StockIn i={modal.i} onClose={close} onDone={done('Stock-in recorded')} />,
    take: () => <StockTake i={modal.i} onClose={close} onDone={done('Stock adjusted')} />,
    hist: () => <History i={modal.i} onClose={close} />,
    add: () => <AddIngredient onClose={close} onDone={done('Ingredient added')} />,
    waste: () => <WasteSheet onClose={close} onDone={(m) => done(m)()} />,
    remove: () => (
      <Modal title={`Remove ${modal.i.name}?`} w={460} onClose={close}
        foot={<><Btn kind="outline-secondary" onClick={close}>Cancel</Btn><ActBtn kind="danger" busy="Removing…" onClick={() => remove(modal.i)}>Remove</ActBtn></>}><div>It will no longer be listed.</div></Modal>),
    blocked: () => (
      <Modal title={`${modal.i.name} cannot be removed`} w={460} onClose={close} foot={<Btn onClick={close}>Close</Btn>}>
        <Alert tone="danger" title={modal.e.message} text={modal.e.hint} /></Modal>),
  }
  const lowNames = data?.low_names || []
  return (
    <StaffPage title="Inventory" act="Inventory" modal={modal && modals[modal.kind]()}
      head={<><Btn kind="outline-secondary" i="clipboard-minus" onClick={() => setModal({ kind: 'waste' })}>Record waste</Btn>
        <Btn i="plus-lg" onClick={() => setModal({ kind: 'add' })}>Add ingredient</Btn></>}>
      {data && <div className="d-flex gap-3">
        <Stat icon="box-seam" label="Ingredients" value={data.count} sub="Tracked by recipe" />
        <Stat icon="exclamation-triangle-fill" tone="red" label="Below minimum" value={data.low_count}
          sub={lowNames.length ? lowNames.join(lowNames.length === 2 ? ' and ' : ', ') : 'None'} />
        <Stat icon="box-arrow-in-down" label="Last stock-in" value={last ? fmtWhen(last.at) : 'None yet'}
          sub={last ? `${last.name} ${fmtQty(last.quantity, last.unit)}${last.note ? ` from ${last.note}` : ''}` : 'Record deliveries with Stock in'} /></div>}
      <Tabs active={tab} onChange={setTab} labels={[<>All ingredients <span className="badge qs-b-neutral ms-2">{data?.count ?? ''}</span></>,
        <>Low stock <span className="badge qs-b-danger-solid ms-2">{data?.low_count ?? ''}</span></>]} />
      <div className="qs-toolbar"><div style={{ width: 280 }}><Field value={q} onChange={setQ} ph="Search ingredients" pre={<I n="search" />} aria="Search ingredients" /></div>
        <div className="ms-auto small text-body-secondary">Stock drops automatically when an order is confirmed</div></div>
      {data && <Tbl empty={q.trim() ? `No ingredient matches "${q.trim()}".` : tab === 1 ? 'No ingredient is low.' : 'No ingredients yet.'}
        heads={['Ingredient', 'Stock level', 'Used in', { h: '', ...R }]} rows={data.ingredients.map((i) => ({ key: i.ingredient_id, cls: i.is_low ? 'table-danger' : '', c: [
        <b>{i.name}</b>,
        <div className={`qs-meter${i.is_low ? ' low' : ''}`}><span className="trk" role="img" aria-label={`${fmtQty(i.current_stock, i.unit)} in stock, minimum ${fmtQty(i.min_level, i.unit)}`}>
          <i style={{ width: `${i.pct}%` }} /><em /></span>
          <span><b>{fmtQty(i.current_stock, i.unit)}</b> <span className="text-body-secondary">min {fmtQty(i.min_level, i.unit)}</span></span>
          {i.is_low && <Badge tone="danger-solid">Low</Badge>}</div>,
        <span className={i.is_low ? '' : 'text-body-secondary'}>{i.used_in.length ? `${i.used_in.length} ${i.used_in.length === 1 ? 'dish' : 'dishes'}` : 'Not in any recipe'}</span>,
        <div className="d-flex gap-2 justify-content-end"><Btn kind="outline-primary" sm onClick={() => setModal({ kind: 'in', i })}>Stock in</Btn>
          <Btn kind="outline-secondary" sm onClick={() => setModal({ kind: 'take', i })}>Adjust</Btn>
          <IconBtn icon="clock-history" label={`History of ${i.name}`} onClick={() => setModal({ kind: 'hist', i })} />
          <IconBtn icon="trash" label={`Remove ${i.name}`} onClick={() => setModal({ kind: 'remove', i })} /></div>] }))} />}
      {toast(false)}
    </StaffPage>
  )
}
