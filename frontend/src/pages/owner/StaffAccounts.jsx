// Board: owner → staff-settings: Account list, Add account, Staff ID taken, Password too short,
// Staff · Cashier permissions. FR-SH-03. Accounts are deactivated, never deleted.
import { useState } from 'react'
import { get, patch, post, put } from '../../api/client'
import { ActBtn, I, Badge, Btn, Field, Modal, Tabs, Tbl, Toggle, useToast } from '../../components/lib'
import { fmtWhen } from '../../components/format'
import { useLoad } from '../../components/usePolling'
import { useAuth } from '../../auth/AuthContext'
import { StaffPage, useStaffData } from '../../layout/frames'

const R = { c: 'text-end' }
const ROLES = [['Owner', 'Everything, including back office'], ['Cashier', 'Front of house: orders, tables, queue, payments'], ['Kitchen', 'Kitchen view only']]

function StaffForm({ onClose, onSaved }) {
  const [v, setV] = useState({ name: '', login_id: '', password: '', role: 'Cashier' })
  const [errs, setErrs] = useState({})
  const [busy, setBusy] = useState(false)
  const set = (k) => (x) => { setV((s) => ({ ...s, [k]: x })); setErrs((e) => ({ ...e, [k]: undefined })) }
  const save = async () => {
    setBusy(true)
    try { await post('/api/staff', v); onSaved(v) } catch (e) { setErrs(e.fields || { name: e.message }) } finally { setBusy(false) }
  }
  return (
    <Modal title="Add staff account" w={440} onClose={onClose}
      foot={<><Btn kind="outline-secondary" onClick={onClose}>Cancel</Btn><Btn onClick={save} dis={busy}>Create account</Btn></>}>
      <Field label="Name" value={v.name} onChange={set('name')} err={errs.name} />
      <Field label="Staff ID" value={v.login_id} onChange={set('login_id')} err={errs.login_id} help={errs.login_id ? '' : 'Used to sign in'} autoCapitalize="none" />
      <Field label="Password" value={v.password} onChange={set('password')} err={errs.password} help={errs.password ? '' : 'At least 8 characters'} type="password" autoComplete="new-password" />
      <fieldset className="d-flex flex-column gap-2"><legend className="form-label">Role</legend>
        {ROLES.map(([r, d]) => (
          <label key={r} className={`qs-opt${v.role === r ? ' on' : ''}`}>
            <span className="flex-grow-1"><span className="d-block fw-semibold">{r}</span><span className="d-block small text-body-secondary">{d}</span></span>
            <input className="form-check-input mt-0" type="radio" name="role" checked={v.role === r} onChange={() => set('role')(r)} /></label>
        ))}</fieldset>
    </Modal>
  )
}

function ResetForm({ s, onClose, onSaved }) {
  const [pw, setPw] = useState('')
  const [err, setErr] = useState(null)
  const save = async () => {
    if (pw.trim().length < 8) { setErr('Use at least 8 characters.'); return }    // empty would keep the old password (#20)
    try { await patch(`/api/staff/${s.staff_id}`, { password: pw }); onSaved() }
    catch (e) { setErr(e.fields?.password || e.message) }
  }
  return (
    <Modal title={`Reset password · ${s.name}`} w={440} onClose={onClose}
      foot={<><Btn kind="outline-secondary" onClick={onClose}>Cancel</Btn><Btn onClick={save}>Save password</Btn></>}>
      <Field label="Password" value={pw} onChange={(x) => { setPw(x); setErr(null) }} err={err} help={err ? '' : 'At least 8 characters'} type="password" autoComplete="new-password" />
    </Modal>
  )
}

function Perm({ title, desc, children }) {
  return <div className="d-flex align-items-center gap-3 py-3 border-bottom"><div className="flex-grow-1 min-w-0"><div className="fw-semibold">{title}</div>
    <div className="small text-body-secondary">{desc}</div></div>{children}</div>
}
const Locked = ({ t }) => <span className="d-inline-flex align-items-center gap-2 small fw-semibold text-body-secondary"><I n="lock" />{t}</span>

function Permissions() {
  const { setPerms } = useStaffData()
  const { data, setData } = useLoad(() => get('/api/settings'))
  const [err, setErr] = useState(null)
  if (!data) return null
  const change = async (k, v) => {
    const next = { cashier_photos: data.cashier_photos, photo_approval: data.photo_approval, cashier_unavailable: data.cashier_unavailable, [k]: v }
    const before = data
    setData({ ...data, ...next }); setErr(null)
    try {
      const r = await put('/api/settings/photo-rules', next)
      setData(r); setPerms({ cashier_photos: r.cashier_photos, photo_approval: r.photo_approval, cashier_unavailable: r.cashier_unavailable })
    } catch (e) { setData(before); setErr(e.message) }    // switch goes back when the save fails (#13)
  }
  return (
    <div className="card" style={{ maxWidth: 760 }}><div className="card-body"><h2 className="fs-5 mb-1">What cashiers can do</h2>
      <div className="small text-body-secondary">Applies to all Cashier accounts.</div>
      {err && <div className="invalid-feedback d-block">{err}</div>}
      <Perm title="Orders, tables, queue and payments" desc=""><Locked t="Always on" /></Perm>
      <Perm title="Mark dishes unavailable" desc="When stock runs low."><Toggle label="Cashiers can mark dishes unavailable" on={data.cashier_unavailable} onChange={(v) => change('cashier_unavailable', v)} /></Perm>
      <Perm title="Add or replace dish photos" desc="Photos only, not prices or recipes."><Toggle label="Cashiers can add or replace dish photos" on={data.cashier_photos} onChange={(v) => change('cashier_photos', v)} /></Perm>
      <Perm title="Staff photos need my approval" desc="Approve each photo before it goes live."><Toggle label="Staff photos need my approval" on={data.photo_approval} onChange={(v) => change('photo_approval', v)} /></Perm>
      <Perm title="Prices, recipes, new dishes, stock-in, vouchers, reports" desc="Back office."><Locked t="Owner only" /></Perm>
    </div></div>
  )
}

export default function StaffAccounts() {
  const { staff: me } = useAuth()
  const [tab, setTab] = useState(0)
  const { data, reload } = useLoad(() => get('/api/staff'))
  const [modal, setModal] = useState(null)       // 'add' | staff row (reset)
  const [deact, setDeact] = useState(null)       // staff row waiting for 'Deactivate' to be confirmed (#20)
  const [err, setErr] = useState(null)
  const [toast, show] = useToast()                // "Account added", "Password reset" … (QA run 4)
  const toggle = async (s) => {
    setErr(null)
    try {
      await post(`/api/staff/${s.staff_id}/${s.status === 'Active' ? 'deactivate' : 'reactivate'}`); reload()
      show(s.status === 'Active' ? `${s.name} deactivated` : `${s.name} can sign in again`)
    } catch (e) { setErr(e.message) }
    setDeact(null)
  }
  const close = () => setModal(null)
  return (
    <StaffPage title="Staff accounts" act="Staff" upd={false} sub={tab === 1 ? 'Permissions' : undefined}
      head={tab === 0 && <Btn i="plus-lg" onClick={() => setModal('add')}>Add staff account</Btn>}
      modal={modal === 'add' ? <StaffForm onClose={close} onSaved={(v) => { close(); reload(); show(`${v.name} added. Staff ID: ${v.login_id}`) }} />
        : modal ? <ResetForm s={modal} onClose={close} onSaved={() => { close(); show(`Password reset for ${modal.name}`) }} />
        : deact ? <Modal title={`Deactivate ${deact.name}?`} w={420} onClose={() => setDeact(null)}
            foot={<><Btn kind="outline-secondary" onClick={() => setDeact(null)}>Keep active</Btn><ActBtn kind="danger" busy="Deactivating…" onClick={() => toggle(deact)}>Deactivate</ActBtn></>}>
            <div>{deact.name} can't sign in any more. Their past orders and payments stay on record.</div></Modal> : null}>
      <Tabs labels={['Accounts', 'Permissions']} active={tab} onChange={setTab} />
      {toast(false)}
      {tab === 1 ? <Permissions /> : (
        <>
          {err && <div className="invalid-feedback d-block">{err}</div>}
          {data && <Tbl heads={['Name', 'Staff ID', 'Role', 'Status', 'Last sign-in', { h: '', ...R }]} rows={data.map((s) => ({
            key: s.staff_id, cls: s.status === 'Inactive' ? 'qs-void' : '',
            c: [<b>{s.name}</b>, s.login_id, s.role, <Badge tone={s.status === 'Active' ? 'brand' : 'neutral'}>{s.status}</Badge>, fmtWhen(s.last_sign_in),
              <div className="d-flex gap-2 justify-content-end"><Btn kind="outline-secondary" sm onClick={() => setModal(s)}>Reset password</Btn>
                {s.staff_id !== me?.staff_id && <Btn kind="outline-secondary" sm onClick={() => (s.status === 'Active' ? setDeact(s) : toggle(s))}>{s.status === 'Active' ? 'Deactivate' : 'Reactivate'}</Btn>}</div>] }))} />}
        </>
      )}
    </StaffPage>
  )
}
