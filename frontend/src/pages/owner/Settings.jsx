// Board: owner → staff-settings: Settings · Rates, Settings · Walk-in queue rules, Settings · Rate out of range.
import { useState } from 'react'
import { get, put } from '../../api/client'
import { Btn, Field, Tile, Toggle, rm } from '../../components/lib'
import { useLoad } from '../../components/usePolling'
import { StaffPage } from '../../layout/frames'

// Same order of operations as the backend billing service, for the example line only.
const r2 = (x) => Math.round((x + Number.EPSILON) * 100) / 100
function example(sc, sst) {
  const sub = 35.40
  const s = r2(sub * sc / 100)
  const t = r2((sub + s) * sst / 100)
  return `On RM35.40: service ${rm(s)}, SST ${rm(t)}, total ${rm(sub + s + t)}.`
}
// checked in the browser too, with words for a percentage (#53)
const rateErr = (v) => {
  const t = String(v).trim()
  if (t === '' || Number.isNaN(Number(t))) return 'Enter a percentage such as 10.'
  if (!/^\d+(\.\d{1,2})?$/.test(t)) return Number(t) < 0 ? 'Enter a rate from 0 to 20%.' : 'Use at most 2 decimal places.'
  if (Number(t) > 20) return 'Enter a rate from 0 to 20%.'
  return null
}
const okRate = (v) => !rateErr(v)

function Rates({ s, onSaved }) {
  const init = { service_charge_rate: String(Number(s.service_charge_rate)), sst_rate: String(Number(s.sst_rate)) }
  const [v, setV] = useState(init)
  const [errs, setErrs] = useState({})
  const set = (k) => (x) => { setV((o) => ({ ...o, [k]: x })); setErrs((e) => ({ ...e, [k]: undefined })) }
  const save = async () => {
    const mine = { service_charge_rate: rateErr(v.service_charge_rate), sst_rate: rateErr(v.sst_rate) }
    if (mine.service_charge_rate || mine.sst_rate) { setErrs(mine); return }
    try { onSaved(await put('/api/settings/rates', v)) } catch (e) { setErrs(e.fields || {}) }
  }
  const bad = !okRate(v.service_charge_rate) || !okRate(v.sst_rate) || errs.service_charge_rate || errs.sst_rate
  return (
    <div className="card" style={{ maxWidth: 640 }}><div className="card-body d-flex flex-column gap-3">
      <div><h2 className="fs-5">Service charge and SST</h2><div className="small text-body-secondary">Shown as separate lines on every bill.</div></div>
      <div className="d-flex gap-3 align-items-start">
        <div className="flex-fill"><Field label="Service charge" value={v.service_charge_rate} onChange={set('service_charge_rate')} suf="%" type="number"
          err={errs.service_charge_rate} help={errs.service_charge_rate ? '' : '0 to 20%. 0 turns it off.'} /></div>
        <div className="flex-fill"><Field label="SST" value={v.sst_rate} onChange={set('sst_rate')} suf="%" type="number"
          err={errs.sst_rate} help={errs.sst_rate ? '' : '0 to 20%. 0 turns it off.'} /></div>
      </div>
      <div className="alert alert-secondary mb-0 small">{bad ? 'Fix the rate to see the example.' : example(Number(v.service_charge_rate), Number(v.sst_rate))}</div>
      <div className="d-flex gap-2"><Btn onClick={save}>Save rates</Btn><Btn kind="outline-secondary" onClick={() => { setV(init); setErrs({}) }}>Discard changes</Btn></div>
    </div></div>
  )
}

function QueueRules({ s, onSaved, justSaved }) {
  const init = { own: s.party_limit !== null, party_limit: s.party_limit ?? '', hold_minutes: String(s.hold_minutes),
    closed_flag_minutes: String(s.closed_flag_minutes), ask_still_here: s.ask_still_here }
  const [v, setV] = useState(init)
  const [errs, setErrs] = useState({})
  // "Saved" after a save, like Membership; the card restarts from the server's answer, so it is passed in (#61)
  const [saved, setSaved] = useState(!!justSaved)
  const set = (k) => (x) => { setV((o) => ({ ...o, [k]: x })); setErrs((e) => ({ ...e, [k]: undefined })); setSaved(false) }
  const save = async () => {
    if (v.own && !(Number.isInteger(Number(v.party_limit)) && Number(v.party_limit) >= 1 && String(v.party_limit).trim() !== '')) {
      setErrs({ party_limit: 'Enter a limit from 1 to 20.' }); return      // the server's words (#53)
    }
    try {
      onSaved(await put('/api/settings/queue-rules', { party_limit: v.own ? Number(v.party_limit) : null,
        hold_minutes: Number(v.hold_minutes), closed_flag_minutes: Number(v.closed_flag_minutes), ask_still_here: v.ask_still_here }))
    } catch (e) { setErrs(e.fields || {}) }
  }
  return (
    <div className="card" style={{ maxWidth: 640 }}><div className="card-body d-flex flex-column gap-3">
      <div><h2 className="fs-5">Walk-in queue</h2><div className="small text-body-secondary">Applies to new tickets.</div></div>
      <fieldset className="d-flex flex-column gap-2"><legend className="form-label">Largest party that can join</legend>
        <label className={`qs-opt${!v.own ? ' on' : ''}`}><Tile icon="grid-3x3-gap" />
          <span className="flex-grow-1"><span className="d-block fw-semibold">Match my largest table: {s.largest_table ?? 0} people</span>
            <span className="d-block small text-body-secondary">Now {s.largest_table ?? 0}{s.largest_table_label ? ` (${s.largest_table_label})` : ''}. Updates with your tables.</span></span>
          <input className="form-check-input mt-0" type="radio" name="maxp" checked={!v.own} onChange={() => set('own')(false)} /></label>
        <label className={`qs-opt${v.own ? ' on' : ''}`}><Tile icon="people" />
          <span className="flex-grow-1"><span className="d-block fw-semibold">Set my own limit</span>
            <span className="d-block small text-body-secondary">For example 12, when joining tables.</span></span>
          <input className="form-check-input mt-0" type="radio" name="maxp" checked={v.own} onChange={() => set('own')(true)} /></label>
        {v.own && <Field label="Largest party" value={v.party_limit} onChange={set('party_limit')} type="number" suf="people" err={errs.party_limit} />}
      </fieldset>
      <div className="d-flex gap-3 align-items-start">
        <div className="flex-fill"><Field label="Hold the table after calling" value={v.hold_minutes} onChange={set('hold_minutes')} suf="min" type="number"
          err={errs.hold_minutes} help={errs.hold_minutes ? '' : 'Staff can call the next group straight away.'} /></div>
        <div className="flex-fill"><Field label="Flag closed pages after" value={v.closed_flag_minutes} onChange={set('closed_flag_minutes')} suf="min" type="number"
          err={errs.closed_flag_minutes} help={errs.closed_flag_minutes ? '' : 'Shown amber on the Queue page.'} /></div>
      </div>
      <div className="d-flex align-items-center gap-3"><Toggle label={'Ask "Are you still here?" when 2 groups are ahead'} on={v.ask_still_here} onChange={set('ask_still_here')} />
        <span>Ask "Still here?" at 2 groups ahead</span></div>
      <div className="d-flex gap-2 align-items-center"><Btn onClick={save}>Save queue rules</Btn><Btn kind="outline-secondary" onClick={() => { setV(init); setErrs({}); setSaved(false) }}>Discard changes</Btn>
        {saved && <span className="small text-primary" role="status">Saved</span>}</div>
    </div></div>
  )
}

// Membership: how many ringgit earn 1 point (whole points only), and what joining costs.
function Membership({ s, onSaved, justSaved }) {
  const init = { rm_per_point: String(s.rm_per_point ?? 1), paid: Number(s.membership_fee) > 0, membership_fee: Number(s.membership_fee) > 0 ? String(Number(s.membership_fee)) : '10' }
  const [v, setV] = useState(init)
  const [errs, setErrs] = useState({})
  const [saved, setSaved] = useState(!!justSaved)
  const set = (k) => (x) => { setV((o) => ({ ...o, [k]: x })); setErrs((e) => ({ ...e, [k]: undefined })); setSaved(false) }
  const save = async () => {
    try {
      onSaved(await put('/api/settings/membership', { rm_per_point: Number(v.rm_per_point), membership_fee: v.paid ? v.membership_fee : '0' }), true)
    } catch (e) { setErrs(e.fields || {}) }
  }
  const per = Number(v.rm_per_point)
  const ex = per >= 1 ? `A RM${(per * 4 + per / 2).toFixed(2)} bill earns ${Math.floor((per * 4 + per / 2) / per)} points.` : ''
  return (
    <div className="card" style={{ maxWidth: 640 }}><div className="card-body d-flex flex-column gap-3">
      <div><h2 className="fs-5">Membership and points</h2><div className="small text-body-secondary">
        Points come only from dishes with "Earns points" switched on (Menu › edit dish). Members spend points on reward dishes.</div></div>
      <Field label="Points rate" value={v.rm_per_point} onChange={set('rm_per_point')} pre="RM" suf="= 1 point" type="number"
        err={errs.rm_per_point} help={errs.rm_per_point ? '' : `Whole points only, rounded down. ${ex}`} />
      <fieldset className="d-flex flex-column gap-2"><legend className="form-label">Joining</legend>
        <label className={`qs-opt${!v.paid ? ' on' : ''}`}><Tile icon="person-plus" />
          <span className="flex-grow-1"><span className="d-block fw-semibold">Free to join</span>
            <span className="d-block small text-body-secondary">Customers can join on the payment page.</span></span>
          <input className="form-check-input mt-0" type="radio" name="fee" checked={!v.paid} onChange={() => set('paid')(false)} /></label>
        <label className={`qs-opt${v.paid ? ' on' : ''}`}><Tile icon="cash-coin" />
          <span className="flex-grow-1"><span className="d-block fw-semibold">Membership fee</span>
            <span className="d-block small text-body-secondary">Added to the bill the customer joins on.</span></span>
          <input className="form-check-input mt-0" type="radio" name="fee" checked={v.paid} onChange={() => set('paid')(true)} /></label>
        {v.paid && <Field label="Fee" value={v.membership_fee} onChange={set('membership_fee')} pre="RM" type="number" err={errs.membership_fee} />}
      </fieldset>
      <div className="d-flex gap-2 align-items-center"><Btn onClick={save}>Save membership</Btn>
        <Btn kind="outline-secondary" onClick={() => { setV(init); setErrs({}) }}>Discard changes</Btn>
        {saved && <span className="small text-primary">Saved</span>}</div>
    </div></div>
  )
}

export default function Settings() {
  const { data, setData } = useLoad(() => get('/api/settings'))
  // Only the card that was saved restarts from the server's answer; the others keep unsaved edits (#19).
  const [keys, setKeys] = useState({ r: 0, m: 0, q: 0 })
  const saved = (k) => (s) => { setData(s); setKeys((o) => ({ ...o, [k]: o[k] + 1 })) }
  return (
    <StaffPage title="Settings" act="Settings" upd={false}>
      {data && <Rates key={`r${keys.r}`} s={data} onSaved={saved('r')} />}
      {data && <Membership key={`m${keys.m}`} s={data} onSaved={saved('m')} justSaved={keys.m > 0} />}
      {data && <QueueRules key={`q${keys.q}`} s={data} onSaved={saved('q')} justSaved={keys.q > 0} />}
    </StaffPage>
  )
}
