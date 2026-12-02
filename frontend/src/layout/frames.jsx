// The layouts from design/src/lib.mjs:
//   sp  staff phone      – app bar (menu button, title, "N low"), body, action bar, 5 tabs
//   ct  counter tablet   – same app bar, wider body, no tab bar
//   pc  owner PC         – sidebar (Front of house / Back office), page header, body
//   tb  kitchen tablet   – kitchen bar, no navigation
//   ph  customer phone   – restaurant header with Call waiter
// Which one a staff page uses: Owner on a wide screen → pc, Cashier on a wide screen → ct,
// any staff on a phone → sp (team decision for states the board does not draw).
import { createContext, useContext, useEffect, useState } from 'react'
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom'
import { get } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { Btn, I, Modal, Tile, Upd, rm } from '../components/lib'
import { fmtAgo } from '../components/format'

export const RESTAURANT = import.meta.env.VITE_RESTAURANT_NAME || 'Restoran Sri Melur'

// lib.mjs TABS and NAV, with the route each one opens
export const TABS = [['Home', 'house-door', '/home'], ['Tables', 'grid-3x3-gap', '/tables'], ['Orders', 'clipboard2-check', '/orders'],
  ['Queue', 'people', '/queue'], ['Pay', 'wallet2', '/pay']]
const FILL = { wallet2: 'wallet-fill' }
export const NAV = [['Front of house'], ['Home', 'house-door', '/home'], ['Tables', 'grid-3x3-gap', '/tables'], ['Orders', 'clipboard2-check', '/orders'],
  ['Queue', 'people', '/queue'], ['Payments', 'wallet2', '/pay'], ['Members', 'person-badge', '/members'], ['Kitchen view', 'clock', '/kitchen'],
  ['Back office'], ['Menu', 'list', '/owner/menu'], ['Inventory', 'box-seam', '/owner/inventory'], ['Tables & QR', 'qr-code', '/owner/tables'],
  ['Vouchers', 'ticket-perforated', '/owner/vouchers'], ['Transactions', 'credit-card', '/owner/transactions'], ['Reports', 'graph-up', '/owner/reports'],
  ['Staff', 'person', '/owner/staff'], ['Settings', 'sliders', '/owner/settings']]

// A Cashier sees every front-of-house item, plus Tables & QR from the back office
// ("Menu" opens the cashier's dish-photo page, "Transactions" today's payments).
function navFor(role) {
  if (role === 'Owner') return NAV
  const front = NAV.slice(1, NAV.findIndex((x) => x[0] === 'Back office'))
  return [['Front of house'], ...front, ['Menu', 'list', '/menu'], ['Transactions', 'credit-card', '/pay/transactions'],
    ['Back office'], ...NAV.filter(([l]) => l === 'Tables & QR')]
}

// ---------------------------------------------------------------- shared staff data (low stock, permissions)
const StaffCtx = createContext({ low: 0, perms: null, refreshLow: () => {} })
export const useStaffData = () => useContext(StaffCtx)

// Orders the "New order" banner has been dismissed for (opened, confirmed, rejected or edited)
const SEEN_KEY = 'qs_seen_orders'
const seen = () => { try { return JSON.parse(localStorage.getItem(SEEN_KEY)) || [] } catch { return [] } }

export function StaffData({ children }) {
  const { staff } = useAuth()
  const [low, setLow] = useState(0)
  const [perms, setPerms] = useState(null)
  const [pending, setPending] = useState([])
  const [, setSeenTick] = useState(0)
  const loadPending = () => get('/api/orders', { status: 'Pending' }).then((r) => setPending(r.orders)).catch(() => {})
  useEffect(() => {
    if (!staff || staff.role === 'Kitchen') return
    let stop = false
    const load = () => get('/api/orders', { status: 'Pending' }).then((r) => { if (!stop) setPending(r.orders) }).catch(() => {})
    load()
    const t = setInterval(load, 5000)
    return () => { stop = true; clearInterval(t) }
  }, [staff])
  // An order that staff confirmed, rejected or edited no longer needs the "New order" banner (#33)
  const markSeen = (ids) => {
    try { localStorage.setItem(SEEN_KEY, JSON.stringify([...seen(), ...ids].slice(-200))) } catch { /* ignore */ }
    setSeenTick((x) => x + 1)
    loadPending()
  }
  const refreshLow = () => get('/api/alerts/low-stock').then((r) => setLow(r.count)).catch(() => {})
  useEffect(() => {
    if (!staff || staff.role === 'Kitchen') return
    refreshLow()
    get('/api/permissions').then(setPerms).catch(() => {})
    const t = setInterval(refreshLow, 30000)
    return () => clearInterval(t)
  }, [staff])
  return <StaffCtx.Provider value={{ low, perms, refreshLow, setPerms, pending, markSeen }}>{children}</StaffCtx.Provider>
}

export function useWide(min = 1024) {
  const q = `(min-width: ${min}px)`
  const [wide, setWide] = useState(() => window.matchMedia(q).matches)
  useEffect(() => {
    const m = window.matchMedia(q)
    const on = () => setWide(m.matches)
    m.addEventListener('change', on)
    return () => m.removeEventListener('change', on)
  }, [q])
  return wide
}

export function useFrame() {
  const { staff } = useAuth()
  const wide = useWide()
  if (staff?.role === 'Kitchen') return 'tb'
  if (!wide) return 'ph'
  return staff?.role === 'Owner' ? 'pc' : 'ct'
}

// Back button on every page that is not a main menu item: goes back in the app's history,
// or to the parent page when the page was opened directly (e.g. from a link).
const TOP = new Set([...NAV.filter((x) => x[2]).map((x) => x[2]), '/menu', '/pay/transactions', '/kitchen'])
const PARENT = [['/owner/menu/', '/owner/menu'], ['/members/', '/members'], ['/pay/tx/', '/pay/transactions'], ['/pay', '/home']]
function useBack() {
  const loc = useLocation()
  const nav = useNavigate()
  if (TOP.has(loc.pathname)) return null
  return () => {
    if ((window.history.state?.idx ?? 0) > 0) nav(-1)
    else nav((PARENT.find(([p]) => loc.pathname.startsWith(p)) || [null, '/home'])[1])
  }
}

// ☰ menu: the role's sidebar items that are not in the tab bar, then the user and Sign out
function MenuSheet({ onClose }) {
  const { staff, signOut } = useAuth()
  const frame = useFrame()
  // On the phone the tab bar already has Home, Tables, Orders, Queue and Pay. The counter tablet
  // has no tab bar, so its menu lists every page (Home included).
  const tabRoutes = frame === 'ph' ? TABS.map((t) => t[2]) : []
  const items = navFor(staff.role).filter(([, ic, to]) => !ic || !tabRoutes.includes(to))
  const groups = items.filter((x, k) => x[1] || (items[k + 1] && items[k + 1][1]))
  return (
    <Modal title="Menu" sheet onClose={onClose}>
      <div className="d-flex flex-column gap-1">
        {groups.map(([l, ic, to]) => (ic
          ? <Link key={l} to={to} className="qs-side-link" onClick={onClose}><I n={ic} /><span className="flex-grow-1">{l}</span></Link>
          : <div key={l} className="qs-side-label">{l}</div>))}
      </div>
      <div className="qs-side-user"><div className="flex-grow-1"><div className="fw-medium">{staff.name}</div>
        <div className="small text-secondary">{staff.role}</div></div>
        <button type="button" className="btn qs-appbar-btn" aria-label="Sign out" onClick={signOut}><I n="box-arrow-right" /></button></div>
    </Modal>
  )
}

function AppBar({ title }) {
  const { staff } = useAuth()
  const { low } = useStaffData()
  const [menu, setMenu] = useState(false)
  const loc = useLocation()
  const back = useBack()
  useEffect(() => setMenu(false), [loc.pathname])
  return (
    <>
      <header className="qs-appbar">
        {back
          ? <button type="button" className="btn qs-appbar-btn" aria-label="Back" onClick={back}><I n="arrow-left" /></button>
          : <button type="button" className="btn qs-appbar-btn" aria-label="Menu" onClick={() => setMenu(true)}><I n="list" /></button>}
        <h1>{title}</h1>
        {low > 0 && <Link to={staff.role === 'Owner' ? '/owner/inventory' : '/home'} className="qs-low"><I n="exclamation-triangle-fill" /> {low} low</Link>}
      </header>
      {menu && <MenuSheet onClose={() => setMenu(false)} />}
    </>
  )
}

function TabBar({ tab }) {
  return (
    <nav className="qs-tabbar" aria-label="Front of house">
      {TABS.map(([l, ic, to]) => (
        <Link key={l} to={to} className={l === tab ? 'active' : undefined} aria-current={l === tab ? 'page' : undefined}>
          <span className="tic"><I n={l === tab ? FILL[ic] || ic + '-fill' : ic} /></span><span>{l}</span>
        </Link>
      ))}
    </nav>
  )
}

function Sidebar({ act }) {
  const { staff, signOut } = useAuth()
  const { low } = useStaffData()
  return (
    <nav className="qs-side" aria-label="Main">
      <div className="qs-brand"><span className="qs-logo">Q</span>QuickServe</div>
      {NAV.map(([l, ic, to]) => (ic ? (
        <NavLink key={l} to={to} className={`qs-side-link${l === act ? ' active' : ''}`} aria-current={l === act ? 'page' : undefined}>
          <I n={ic} /><span className="flex-grow-1">{l}</span>
          {l === 'Inventory' && low > 0 && <span className="badge qs-b-danger-solid">{low}</span>}
        </NavLink>
      ) : <div key={l} className="qs-side-label">{l}</div>))}
      <div className="qs-side-user"><div className="flex-grow-1"><div className="fw-medium">{staff.name}</div>
        <div className="small text-secondary">{staff.role}</div></div>
        <button type="button" className="btn p-0 border-0" aria-label="Sign out" onClick={signOut}><I n="box-arrow-right" /></button></div>
    </nav>
  )
}

// "Pay at the counter" (API.md §12, issue #26): a customer is at the counter waiting to pay.
// Same look as the "New order" banner; Take payment opens that table's payment panel on Tables.
export function CounterBanner({ requests, onTake }) {
  const nav = useNavigate()
  if (!requests?.length) return null
  return requests.map((r) => (
    <div key={r.table_id} className="alert alert-primary d-flex align-items-center gap-2 mb-0" role="status"><span className="qs-ai"><I n="wallet-fill" /></span>
      <div className="flex-grow-1 min-w-0"><div className="fw-semibold">{r.label} is waiting to pay at the counter · {rm(r.amount)}</div>
        <div className="small">{fmtAgo(r.minutes_ago, 'Just now')} · {r.area}</div></div>
      <Btn sm i="cash" onClick={() => (onTake ? onTake(r.table_id) : nav(`/tables?pay=${r.table_id}`))}>Take payment</Btn></div>
  ))
}

// Board: orders · New order arrives – a banner on every staff page until someone opens the order
function NewOrderBanner() {
  const { pending } = useStaffData()
  const nav = useNavigate()
  const [, force] = useState(0)
  const newest = [...pending].reverse().find((o) => !seen().includes(o.order_id))
  if (!newest) return null
  const n = newest.lines.reduce((a, l) => a + l.quantity, 0)
  const open = () => {
    try { localStorage.setItem(SEEN_KEY, JSON.stringify([...seen(), ...pending.map((o) => o.order_id)].slice(-200))) } catch { /* ignore */ }
    force((x) => x + 1); nav('/orders')
  }
  return (
    <div className="alert alert-primary d-flex align-items-center gap-2 mb-0" role="status"><span className="qs-ai"><I n="bell-fill" /></span>
      <div className="flex-grow-1"><div className="fw-semibold">New order from {newest.table_label}</div>
        <div className="small">{n} {n === 1 ? 'dish' : 'dishes'}, {newest.payment_method === 'Cash' ? 'pays at counter' : 'pays online'}, {fmtAgo(newest.minutes)}</div></div>
      <Btn sm onClick={open}>Open</Btn></div>
  )
}

/**
 * One staff page in whichever layout fits.
 *  title  app-bar title (sp/ct) and page-header title (pc)
 *  tab    which bottom tab is active on the phone ('' = none)
 *  act    sidebar item that is active on the PC
 *  sub, head (actions), upd   page header on the PC ("Updated just now" unless upd === false)
 *  bar    action bar above the tab bar (phone)
 *  ctBody custom body for the counter tablet (Table grid)
 */
export function StaffPage({ title, pcTitle, tab = '', act, sub, head, upd = true, bar, modal, ctBody, children }) {
  const frame = useFrame()
  const back = useBack()
  if (frame === 'pc') {
    return (
      <div className="dev dev-pc app">
        <Sidebar act={act} />
        <div className="qs-main">
          <header className="qs-pagehead">
            {back && <button type="button" className="btn btn-outline-secondary btn-sm me-2" aria-label="Back" onClick={back}><I n="arrow-left" /></button>}
            <div className="flex-grow-1"><h1>{pcTitle || title}</h1>{sub && <div className="small text-secondary">{sub}</div>}</div>
            {upd && <Upd />}{head}</header>
          <main className="qs-pcbody"><NewOrderBanner />{children}
            {bar && <div className="qs-pcbar">{bar}</div>}</main>
        </div>
        {modal}
      </div>
    )
  }
  // #63: on the phone and the counter tablet the page's head actions (Save dish, Create voucher, Add dish…)
  // sit in a row that stays under the app bar. A page that passes its own small-screen `bar` (Members,
  // Tables & QR) keeps that instead, so nothing shows twice.
  const headRow = head && !bar ? <div className="qs-headrow">{head}</div> : null
  if (frame === 'ct') {
    return (
      <div className="dev dev-ct qs-staff app">
        <AppBar title={title} />{headRow}
        {ctBody ? <main className="qs-ctbody">{ctBody}</main> : <main className="qs-body"><NewOrderBanner />{children}</main>}
        {bar && <div className="qs-bar">{bar}</div>}
        {/* #32: the counter tablet keeps the tab bar, so Home / Tables / Orders / Queue / Pay are one tap away */}
        <TabBar tab={tab} />
        {modal}
      </div>
    )
  }
  return (
    <div className="dev dev-ph qs-staff app">
      <AppBar title={title} />{headRow}
      <main className="qs-body"><NewOrderBanner />{children}</main>
      {bar && <div className="qs-bar">{bar}</div>}
      <TabBar tab={tab} />
      {modal}
    </div>
  )
}

// ---------------------------------------------------------------- kitchen tablet (tb)
function Clock() {
  const [t, setT] = useState(new Date())
  useEffect(() => { const x = setInterval(() => setT(new Date()), 15000); return () => clearInterval(x) }, [])
  return <div className="qs-kclock">{t.toLocaleTimeString('en-MY', { hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kuala_Lumpur' }).toLowerCase()}</div>
}

export function KitchenPage({ count, onWaste, modal, children }) {
  const { staff, signOut } = useAuth()
  const [menu, setMenu] = useState(false)
  const nav = useNavigate()
  const visitor = staff.role !== 'Kitchen'       // Owner / Cashier opened the Kitchen view from their menu
  return (
    <div className="dev dev-tb app">
      <header className="qs-kbar">
        {visitor && <button type="button" className="btn qs-kmenu" aria-label="Back to Home" onClick={() => nav('/home')}><I n="arrow-left" /></button>}
        <h1>Kitchen</h1><div>{count}</div><div className="ms-auto"><Upd /></div>
        <Btn kind="band" i="clipboard-minus" onClick={onWaste}>Record waste</Btn><Clock />
        <button type="button" className="btn qs-kmenu" aria-label="Account menu" aria-expanded={menu} onClick={() => setMenu((m) => !m)}><I n="three-dots-vertical" /></button>
      </header>
      {menu && (
        <div className="qs-kdrop" role="menu"><div className="small text-body-secondary px-3 pt-2 pb-1">Signed in as {staff.name}</div>
          <button type="button" className="qs-kdrop-item" role="menuitem" onClick={signOut}><I n="box-arrow-right" /> Sign out</button></div>
      )}
      <main className="qs-kbody">{children}</main>
      {modal}
    </div>
  )
}

// "Not available for this account" – Kitchen accounts get the kitchen frame; a Cashier on an
// Owner page gets the same card inside the staff layout with "Back to Home".
export function NotAvailable() {
  const { staff } = useAuth()
  const nav = useNavigate()
  if (staff?.role === 'Kitchen') {
    return (
      <KitchenPage count="">
        <div className="qs-knot"><Tile icon="lock-fill" tone="gray" size="xl" /><div>This page is not available for kitchen accounts.</div>
          <Btn i="arrow-left" onClick={() => nav('/kitchen')}>Back to kitchen view</Btn></div>
      </KitchenPage>
    )
  }
  return (
    <StaffPage title="Not available" tab="">
      <div className="qs-knot"><Tile icon="lock-fill" tone="gray" size="xl" /><div>This page is not available for cashier accounts.</div>
        <Btn i="arrow-left" onClick={() => nav('/home')}>Back to Home</Btn></div>
    </StaffPage>
  )
}

// ---------------------------------------------------------------- customer phone (ph)
// chd(sub, call): restaurant, table, and the Call waiter button on every table page
export function CustomerHeader({ sub, call, onCall, extra, back }) {
  const nav = useNavigate()
  const goBack = back && (() => (typeof back === 'function' ? back() : nav(back)))
  return (
    <header className="qs-chd">
      {goBack && <button type="button" className="btn qs-appbar-btn me-1" aria-label="Back" onClick={goBack}><I n="arrow-left" /></button>}
      <div className="flex-grow-1 min-w-0"><div className="qs-chd-k">{RESTAURANT}</div>
      {sub && <div className="qs-chd-t">{sub}</div>}{extra && <div className="qs-chd-s">{extra}</div>}</div>
      {call === 'called' ? <Btn kind="outline-secondary" i="check-lg" dis>Waiter called</Btn>
        : call ? <Btn kind="outline-secondary" i="bell" onClick={onCall}>Call waiter</Btn> : null}
    </header>
  )
}

export function CustomerPage({ head, bar, modal, bg = '', children }) {
  return (
    <div className={`dev dev-ph app${bg ? ' ' + bg : ''}`}>
      {head}
      <main className="qs-body">{children}</main>
      {bar && <div className="qs-bar">{bar}</div>}
      {modal}
    </div>
  )
}
