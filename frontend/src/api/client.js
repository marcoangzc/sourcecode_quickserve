// The ONE fetch wrapper: React talks only to the FastAPI backend (never to Supabase).
// It attaches the staff JWT and turns every error into { status, code, message, fields }
// so forms can show each message under its field (NFR-07).

export const API_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '')
const TOKEN_KEY = 'qs_token'

export const tokenStore = {
  get: () => { try { return localStorage.getItem(TOKEN_KEY) } catch { return null } },
  set: (t) => { try { localStorage.setItem(TOKEN_KEY, t) } catch { /* private mode */ } },
  clear: () => { try { localStorage.removeItem(TOKEN_KEY) } catch { /* ignore */ } },
}

export class ApiError extends Error {
  constructor(status, body) {
    super(body?.message || 'Something went wrong. Please try again.')
    this.status = status
    this.code = body?.error || 'ERROR'
    this.fields = body?.fields || {}
    this.hint = body?.hint            // e.g. "Order #1042 is still open. Close it first."
    this.orderId = body?.order_id
    this.memberId = body?.member_id
    this.memberName = body?.member_name
  }
}

// Device records (API.md §11): a random id for this browser, sent on every public call as
// X-Device-Id. Never shown and never put in a URL. Private mode: kept in memory for the session.
const DEVICE_KEY = 'qs_device'
let memoryDevice = null
function newId() {
  if (globalThis.crypto?.randomUUID) return crypto.randomUUID()
  const b = crypto.getRandomValues(new Uint8Array(16))       // older browsers: RFC 4122 v4 by hand
  b[6] = (b[6] & 0x0f) | 0x40; b[8] = (b[8] & 0x3f) | 0x80
  const h = [...b].map((x) => x.toString(16).padStart(2, '0')).join('')
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`
}
export function deviceId() {
  try {
    let id = localStorage.getItem(DEVICE_KEY)
    if (!id) { id = memoryDevice || newId(); localStorage.setItem(DEVICE_KEY, id) }
    return id
  } catch {
    if (!memoryDevice) memoryDevice = newId()
    return memoryDevice
  }
}

let onSignedOut = () => {}
export function setSignedOutHandler(fn) { onSignedOut = fn }

export async function api(path, { method = 'GET', body, form, auth = true, query, device = false } = {}) {
  let url = API_URL + path
  if (query) {
    const qs = new URLSearchParams()
    Object.entries(query).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== '') qs.append(k, v) })
    const s = qs.toString()
    if (s) url += (url.includes('?') ? '&' : '?') + s
  }
  const headers = {}
  const token = auth ? tokenStore.get() : null
  if (token) headers.Authorization = `Bearer ${token}`
  if (device || path.startsWith('/api/public/')) headers['X-Device-Id'] = deviceId()
  let payload
  if (form) payload = form
  else if (body !== undefined) { headers['Content-Type'] = 'application/json'; payload = JSON.stringify(body) }

  let res
  try {
    res = await fetch(url, { method, headers, body: payload })
  } catch {
    throw new ApiError(0, { error: 'OFFLINE', message: 'No connection. Check the internet and try again.' })
  }
  const text = await res.text()
  let data = null
  if (text) { try { data = JSON.parse(text) } catch { data = null } }
  if (!res.ok) {
    if (res.status === 401 && token && path !== '/api/auth/login') { tokenStore.clear(); onSignedOut() }
    throw new ApiError(res.status, data)
  }
  return data
}

export const get = (path, query, opts) => api(path, { ...opts, query })
export const post = (path, body, opts) => api(path, { ...opts, method: 'POST', body })
export const put = (path, body, opts) => api(path, { ...opts, method: 'PUT', body })
export const patch = (path, body, opts) => api(path, { ...opts, method: 'PATCH', body })
export const del = (path, opts) => api(path, { ...opts, method: 'DELETE' })

// Customer pages never sign in: they use the token in the link.
// Every pub call carries X-Device-Id (§11).
export const pub = {
  get: (path, query) => api(path, { query, auth: false, device: true }),
  post: (path, body) => api(path, { method: 'POST', body, auth: false, device: true }),
  put: (path, body) => api(path, { method: 'PUT', body, auth: false, device: true }),
  patch: (path, body) => api(path, { method: 'PATCH', body, auth: false, device: true }),
}
