import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { get, post, setSignedOutHandler, tokenStore } from '../api/client'

const AuthCtx = createContext(null)

export function AuthProvider({ children }) {
  const [staff, setStaff] = useState(null)
  const [ready, setReady] = useState(false)
  const [signedOut, setSignedOut] = useState(false)   // true after the Sign out button: no return path (#12)

  const signOut = useCallback(() => { tokenStore.clear(); setSignedOut(true); setStaff(null) }, [])

  useEffect(() => {
    setSignedOutHandler(() => setStaff(null))
    if (!tokenStore.get()) { setReady(true); return }
    get('/api/auth/me').then(setStaff).catch(() => tokenStore.clear()).finally(() => setReady(true))
  }, [])

  const signIn = async (login_id, password) => {
    const r = await post('/api/auth/login', { login_id, password }, { auth: false })
    tokenStore.set(r.access_token)
    setSignedOut(false)
    setStaff(r.staff)
    return r.staff
  }

  return <AuthCtx.Provider value={{ staff, ready, signedOut, signIn, signOut }}>{children}</AuthCtx.Provider>
}

export const useAuth = () => useContext(AuthCtx)

export const homePathFor = (role) => (role === 'Kitchen' ? '/kitchen' : '/home')
