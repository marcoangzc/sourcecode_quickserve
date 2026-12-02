import { useState } from 'react'

// Keeps what the user typed (never cleared on error) and maps API field errors
// to the fields: { values, set, errors, error, submit, busy }.
export function useForm(initial) {
  const [values, setValues] = useState(initial)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  const set = (name) => (v) => {
    setValues((s) => ({ ...s, [name]: v }))
    if (errors[name]) setErrors((e) => { const n = { ...e }; delete n[name]; return n })
  }

  const submit = async (fn) => {
    setBusy(true); setError(null)
    try {
      const r = await fn(values)
      setErrors({})
      return r
    } catch (e) {
      setError(e); setErrors(e.fields || {})
      return undefined
    } finally { setBusy(false) }
  }

  return { values, setValues, set, errors, setErrors, error, setError, submit, busy }
}
