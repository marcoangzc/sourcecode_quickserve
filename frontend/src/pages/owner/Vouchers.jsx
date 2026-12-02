// Board: owner → vouchers (List, Create voucher, No end date, Duplicate code, End date before start).
// FR-MB-01..04. Vouchers are never deleted: deactivate / reactivate.
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { get, patch, post } from '../../api/client'
import { ActBtn, Alert, Badge, Btn, Field, IconBtn, Modal, Tabs, Tbl, Toggle, useToast } from '../../components/lib'
import { useLoad } from '../../components/usePolling'
import { StaffPage } from '../../layout/frames'

const R = { c: 'text-end' }
const TONE = { Active: 'brand', Expired: 'neutral', Deactivated: 'neutral' }

function VoucherForm({ v, onClose, onDone }) {
  const [f, setF] = useState(v ? { code: v.code, discount_type: v.discount_type, value: v.value, min_bill: v.min_bill, start_date: v.start_date,
    end_date: v.end_date || '', members_only: v.members_only, noEnd: !v.end_date }
    : { code: '', discount_type: 'Amount', value: '', min_bill: '', start_date: new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kuala_Lumpur' }), end_date: '', members_only: false, noEnd: false })
  const [errs, setErrs] = useState({})
  const set = (k) => (x) => { setF((s) => ({ ...s, [k]: x })); setErrs((e) => ({ ...e, [k]: undefined })) }
  const save = async () => {
    const body = { code: f.code, discount_type: f.discount_type, value: f.value, min_bill: f.min_bill || '0', start_date: f.start_date || null,
      end_date: f.noEnd ? null : f.end_date || null, members_only: f.members_only }
    // rules across two fields, shown together with the server's field errors (the server checks them only
    // once every field is valid, so without this they appeared one round later)
    const cross = {}
    if (f.discount_type === 'Percent' && Number(f.value) > 100) cross.value = 'Enter 100% or less.'
    if (body.end_date && body.start_date && body.end_date < body.start_date) cross.end_date = 'End date is before the start date.'
    try { await (v ? patch(`/api/vouchers/${v.voucher_id}`, body) : post('/api/vouchers', body)); onDone() }
    catch (e) { setErrs({ ...cross, ...(e.fields || {}) }) }
  }
  const pct = f.discount_type === 'Percent'
  return (
    <Modal title={v ? `Edit voucher ${v.code}` : 'Create voucher'} w={520} onClose={onClose}
      foot={<><Btn kind="outline-secondary" onClick={onClose}>Cancel</Btn><Btn onClick={save}>Save voucher</Btn></>}>
      <Field label="Code" value={f.code} onChange={(x) => set('code')(x.toUpperCase())} err={errs.code} maxLength={20} />
      <fieldset><legend className="form-label">Discount</legend><div className="qs-chipset">
        <button type="button" className={`qs-chip${pct ? ' on' : ''}`} aria-pressed={pct} onClick={() => set('discount_type')('Percent')}>% off</button>
        <button type="button" className={`qs-chip${!pct ? ' on' : ''}`} aria-pressed={!pct} onClick={() => set('discount_type')('Amount')}>RM off</button></div></fieldset>
      <div className="d-flex gap-3 align-items-start">
        {pct ? <Field label="Value" value={f.value} onChange={set('value')} suf="%" c="flex-fill" err={errs.value} inputMode="decimal" />
          : <Field label="Value" value={f.value} onChange={set('value')} pre="RM" c="flex-fill" err={errs.value} inputMode="decimal" />}
        <Field label="Minimum bill" value={f.min_bill} onChange={set('min_bill')} pre="RM" c="flex-fill" err={errs.min_bill} ph="0.00"
          help={Number(f.min_bill || 0) === 0 && !errs.min_bill ? 'No minimum' : ''} inputMode="decimal" /></div>
      <div className="d-flex gap-3 align-items-start">
        <Field label="Start date" value={f.start_date} onChange={set('start_date')} type="date" c="flex-fill" err={errs.start_date} />
        <div className="flex-fill d-flex flex-column gap-2">
          {f.noEnd ? <Field label="End date" value="" ph="No end date" dis help="Valid until you deactivate it" />
            : <Field label="End date" value={f.end_date} onChange={set('end_date')} type="date" err={errs.end_date} />}
          <div className="d-flex align-items-center gap-2"><Toggle label="No end date" on={f.noEnd} onChange={set('noEnd')} /><span className="small fw-semibold">No end date</span></div></div></div>
      <div className="d-flex align-items-center gap-3"><Toggle label="Members only" on={f.members_only} onChange={set('members_only')} /><span>Members only</span></div>
    </Modal>
  )
}

export default function Vouchers() {
  const nav = useNavigate()
  const { data, reload } = useLoad(() => get('/api/vouchers'))
  const [modal, setModal] = useState(null)
  const close = () => setModal(null)
  // #61: Deactivate asks first; both actions say what happened (or why not)
  const [toast, show] = useToast()
  const [err, setErr] = useState(null)
  const [offErr, setOffErr] = useState(null)       // a failed Deactivate stays in its dialog (#65)
  const toggle = async (v) => {
    const off = v.status === 'Active'
    setErr(null); setOffErr(null)
    try {
      await post(`/api/vouchers/${v.voucher_id}/${off ? 'deactivate' : 'reactivate'}`)
      show(off ? `${v.code} deactivated` : `${v.code} is active again`)
      close()
    } catch (e) { if (off && modal?.off) setOffErr(e.message); else setErr(e.message) }
    reload()
  }
  const minText = (m) => (Number(m) > 0 ? `RM${m}` : 'None')
  return (
    <StaffPage title="Vouchers" act="Vouchers" head={<Btn i="plus-lg" onClick={() => setModal({})}>Create voucher</Btn>}
      modal={modal?.off ? (
        <Modal title={`Deactivate ${modal.off.code}?`} w={420} onClose={close}
          foot={<><Btn kind="outline-secondary" onClick={close}>Keep it active</Btn><ActBtn kind="danger" busy="Deactivating…" onClick={() => toggle(modal.off)}>Deactivate</ActBtn></>}>
          {offErr && <Alert tone="danger" title={offErr} />}
          <div>Customers can't use it any more. You can reactivate it later.</div></Modal>)
        : modal && <VoucherForm v={modal.v} onClose={close} onDone={() => { close(); reload() }} />}>
      {err && <Alert tone="danger" title={err} />}
      <Tabs labels={['Vouchers', <>Members <span className="badge qs-b-neutral ms-2">{data?.members ?? ''}</span></>]} active={0}
        onChange={(t) => { if (t === 1) nav('/members') }} />
      {data && <Tbl heads={['Code', 'Discount', 'Minimum bill', 'Valid', { h: 'Used', ...R }, 'Status', { h: '', ...R }]} rows={data.vouchers.map((v) => ({
        key: v.voucher_id, cls: v.status === 'Active' ? '' : 'qs-void',
        c: [<b>{v.code}</b>, v.describe, minText(v.min_bill), v.valid, v.used, <Badge tone={TONE[v.status]}>{v.status}</Badge>,
          <div className="d-flex gap-2 justify-content-end"><IconBtn icon="pencil" label={`Edit ${v.code}`} onClick={() => setModal({ v })} />
            {v.status === 'Active' ? <Btn kind="outline-secondary" sm onClick={() => { setOffErr(null); setModal({ off: v }) }}>Deactivate</Btn>
              : v.status === 'Deactivated' ? <Btn kind="outline-secondary" sm onClick={() => toggle(v)}>Reactivate</Btn> : null}</div>] }))} />}
      {toast(false)}
    </StaffPage>
  )
}
