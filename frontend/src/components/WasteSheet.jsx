// Board: kitchen-view · Record waste (big buttons for wet hands). FR-IN-03.
// Used on the kitchen tablet and from the owner's Inventory page.
import { useEffect, useState } from 'react'
import { get, post } from '../api/client'
import { Btn, Field, Modal, Step, Tile } from './lib'
import { fmtQty } from './format'
import { useLoad } from './usePolling'

const REASONS = ['Dropped', 'Spoiled', 'Burnt', 'Dish remade', 'Extra in a dish']
const STEP = { piece: 1, g: 50, ml: 50 }

export function ingIcon(name) {
  const n = name.toLowerCase()
  if (n.includes('egg')) return ['egg-fill', 'c-orange']
  if (n.includes('rice') || n.includes('flour')) return ['basket-fill', 'c-brown']
  if (n.includes('milk') || n.includes('santan') || n.includes('oil')) return ['droplet-fill', 'c-blue']
  if (n.includes('noodle')) return ['basket2-fill', 'c-teal']
  return ['box-seam', 'c-teal']
}

export default function WasteSheet({ onClose, onDone, wide = 720 }) {
  const { data } = useLoad(() => get('/api/waste/ingredients'))
  const [pick, setPick] = useState(null)
  const [other, setOther] = useState(false)
  const [amount, setAmount] = useState(1)
  const [reason, setReason] = useState('Dropped')
  const [order, setOrder] = useState('')
  const [err, setErr] = useState(null)
  const list = data?.ingredients || []
  const sel = list.find((i) => i.ingredient_id === pick) || list[0]
  const unit = sel?.unit || 'piece'
  const choose = (i) => { setPick(i.ingredient_id); setAmount(STEP[i.unit]); setOther(false); setErr(null) }
  useEffect(() => { if (!pick && list.length) { setPick(list[0].ingredient_id); setAmount(STEP[list[0].unit]) } }, [list, pick])
  const save = async () => {
    try {
      await post('/api/waste', { ingredient_id: sel.ingredient_id, quantity: amount, reason, order_id: order ? Number(order) : null })
      onDone(`${fmtQty(amount, unit)} ${sel.name.toLowerCase()} recorded as waste`)
    } catch (e) { setErr(e.fields?.quantity || e.message) }
  }
  const big = list.slice(0, 5)
  return (
    <Modal title="Record waste" w={wide} onClose={onClose}
      foot={<><Btn kind="outline-secondary" lg onClick={onClose}>Cancel</Btn>
        <Btn lg onClick={save} dis={!sel}>Record {sel ? `${fmtQty(amount, unit)} ${sel.name.toLowerCase()}` : ''}</Btn></>}>
      <fieldset><legend className="form-label fs-6">Ingredient</legend><div className="qs-ing">
        {big.map((i) => { const [ic, tone] = ingIcon(i.name); return (
          <button key={i.ingredient_id} type="button" className={sel?.ingredient_id === i.ingredient_id && !other ? 'on' : ''}
            aria-pressed={sel?.ingredient_id === i.ingredient_id} onClick={() => choose(i)}>
            <Tile icon={ic} tone={tone} size="lg" /><span>{i.name}<small>{fmtQty(i.current_stock, i.unit)} left</small></span></button>) })}
        <button type="button" className={other ? 'on' : ''} aria-pressed={other} onClick={() => setOther(true)}>
          <Tile icon="search" tone="gray" size="lg" /><span>Other<small>Search all {list.length}</small></span></button>
      </div></fieldset>
      {other && <Field value={sel ? String(sel.ingredient_id) : ''} onChange={(v) => choose(list.find((i) => String(i.ingredient_id) === v))} sel aria="Other ingredient"
        options={list.map((i) => ({ value: String(i.ingredient_id), label: `${i.name} · ${fmtQty(i.current_stock, i.unit)} left` }))} />}
      <div className="d-flex align-items-center gap-4"><span className="form-label fs-6 mb-0">How many</span>
        <Step lg q={fmtQty(amount, unit)} min={amount <= STEP[unit]} label={`Quantity of ${sel?.name || 'ingredient'}`}
          onDec={() => setAmount((a) => Math.max(STEP[unit], a - STEP[unit]))} onInc={() => setAmount((a) => a + STEP[unit])} /></div>
      {err && <div className="invalid-feedback d-block">{err}</div>}
      <fieldset><legend className="form-label fs-6">What happened</legend><div className="qs-chipset">
        {REASONS.map((r) => <button key={r} type="button" className={`qs-chip${r === reason ? ' on' : ''}`} aria-pressed={r === reason} onClick={() => setReason(r)}>{r}</button>)}
      </div></fieldset>
      <Field label="Linked order (optional)" value={order} onChange={setOrder} sel
        options={[{ value: '', label: 'Not linked to an order' }, ...(data?.orders || []).map((o) => ({ value: String(o.order_id), label: `#${o.order_id} · ${o.table_label}` }))]} />
    </Modal>
  )
}
