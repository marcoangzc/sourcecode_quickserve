// Board: staff → staff-login (4 states: Kitchen account, Normal, Wrong password, Inactive account).
// FR-SH-01. The error never says which field is wrong; the Staff ID is kept, the password cleared.
import { useState } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { homePathFor, useAuth } from '../auth/AuthContext'
import { Alert, Btn, Field } from '../components/lib'
import { RESTAURANT } from '../layout/frames'

export default function Login() {
  const { staff, signIn, ready } = useAuth()
  const nav = useNavigate()
  const loc = useLocation()
  const [id, setId] = useState('')
  const [pw, setPw] = useState('')
  const [al, setAl] = useState(null)          // 'wrong' | 'inactive' | {text}
  const [errs, setErrs] = useState({})
  const [busy, setBusy] = useState(false)

  if (ready && staff) return <Navigate to={homePathFor(staff.role)} replace />

  const submit = async (e) => {
    e.preventDefault()
    const missing = {}
    if (!id.trim()) missing.id = 'Enter your Staff ID.'
    if (!pw) missing.pw = 'Enter your password.'
    setErrs(missing)
    if (Object.keys(missing).length) return
    setBusy(true); setAl(null)
    try {
      const s = await signIn(id.trim(), pw)
      const from = loc.state?.from
      nav(s.role === 'Kitchen' ? '/kitchen' : from && from !== '/login' ? from : homePathFor(s.role), { replace: true })
    } catch (err) {
      setPw('')
      // a field error from the server goes under its field (e.g. a Staff ID over 30 characters, #53)
      if (err.fields?.login_id || err.fields?.password) { setErrs({ id: err.fields.login_id, pw: err.fields.password }); return }
      setAl(err.code === 'BAD_CREDENTIALS' ? 'wrong' : err.code === 'NOT_ALLOWED' ? 'inactive' : { text: err.message })
    } finally { setBusy(false) }
  }

  return (
    <div className="dev dev-ph app">
      <form className="qs-body mx-auto w-100" style={{ maxWidth: 400 }} onSubmit={submit} noValidate>
        <div className="d-flex align-items-center gap-2 pt-4"><span className="qs-logo">Q</span><span className="fw-semibold">QuickServe</span></div>
        <div><h1 className="h-page">Staff sign in</h1><p className="mb-0 text-body-secondary">{RESTAURANT}</p></div>
        {al === 'wrong' && <Alert tone="danger" title="Staff ID or password is incorrect" text="Check both and try again." />}
        {al === 'inactive' && <Alert tone="danger" title="This account is inactive" text="Ask the owner to reactivate it." />}
        {al?.text && <Alert tone="danger" title={al.text} />}
        <Field label="Staff ID" value={id} onChange={setId} err={errs.id} autoComplete="username" autoCapitalize="none" maxLength={30} />
        <Field label="Password" value={pw} onChange={setPw} err={errs.pw} type="password" autoComplete="current-password" />
        <Btn type="submit" lg block dis={busy}>Sign in</Btn>
        <div className="small text-body-secondary">Forgot your password? Ask the owner.</div>
      </form>
    </div>
  )
}
