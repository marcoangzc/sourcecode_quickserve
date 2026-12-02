// Board: customer → customer-menu: Browsing, Photos still loading, Dish detail, Waiter called, QR expired.
// FR-MN-02 (menu, sold out stays visible), FR-TB-05 (Call waiter, one open call per table).
// The cart is kept on this phone; the cart and order screens are built in step 4.
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { pub } from '../../api/client'
import DishPhoto from '../../components/DishPhoto'
import { Alert, Badge, Btn, I, Modal, Step, Tile, rm } from '../../components/lib'
import { dishIcon } from '../../components/format'
import { bill } from '../../components/billcalc'
import { useLoad, usePolling } from '../../components/usePolling'
import { CustomerHeader, CustomerPage } from '../../layout/frames'
import { hasTicket, usePaidRedirect } from '../../components/paidTicket'

const MAX_QTY = 20

// Board: customer-menu · QR expired (the table token was replaced after payment)
// #39: the message says why the link stopped working; the phone that ordered on that sitting gets its receipt
const EXPIRED = {
  Paid: ['This table is paid', 'Scan the new QR code on the table to order again.'],
  Replaced: ['This QR code was replaced', 'Staff replaced the QR code for this table. Scan the QR code on the table to continue.'],
  Removed: ['This table is no longer in use', 'Please ask staff for help.'],
}
export function ExpiredQr() {
  const { token } = useParams()
  const [params] = useSearchParams()
  const paid = usePaidRedirect()          // this phone's table was just paid → its receipt opens
  const st = useLoad(() => (token ? pub.get('/api/public/qr-status', { table_token: token }) : Promise.resolve(null)), [token])
  const nav = useNavigate()
  const waiting = (paid.data === null && !paid.error && paid.updatedAt === null && hasTicket()) || st.loading
  if (waiting) return <CustomerPage head={<CustomerHeader sub="" call={false} />} />
  const s = st.data
  // Back from a payment page that was closed because the table was paid first (D60): say so, and that nothing was taken
  const closedPay = s?.reason === 'Paid' && params.get('failed') === '1'
  const [title, text] = closedPay
    ? ['This table has been paid', 'Someone at your table already paid the bill, so your payment page was closed. You have not been charged.']
    : EXPIRED[s?.reason] || ['This QR code has expired', 'Scan the QR code on the table, or ask staff for help.']
  const receipt = s?.receipt_token
  return (
    <CustomerPage head={<CustomerHeader sub={s?.table_label ? `Table ${s.table_label}` : ''} call={false} />}
      bar={receipt ? <Btn lg block i="receipt" onClick={() => nav(`/r/${receipt}`)}>View your receipt</Btn>
        : <Btn kind="outline-primary" block i="receipt" onClick={() => nav('/my-orders')}>My records</Btn>}>
      <div className="text-center d-flex flex-column align-items-center gap-2 py-5"><Tile icon={s?.reason === 'Paid' ? 'check-lg' : 'qr-code'} tone="gray" size="xl" />
        <h1 className="fs-4 mt-2">{title}</h1><div className="text-body-secondary">{text}</div>
        {s?.reason === 'Paid' && !receipt && !closedPay && <div className="small text-body-secondary">Paid from this phone? Your receipt is in My records, or ask staff.</div>}</div>
    </CustomerPage>
  )
}

export function useCart(token) {
  const key = `qs_cart_${token}`
  const [cart, setCart] = useState(() => { try { return JSON.parse(sessionStorage.getItem(key)) || {} } catch { return {} } })
  useEffect(() => { try { sessionStorage.setItem(key, JSON.stringify(cart)) } catch { /* private mode */ } }, [key, cart])
  const setQty = (d, q, note) => setCart((c) => {
    const n = { ...c }
    if (q <= 0) delete n[d.item_id]
    else n[d.item_id] = { item_id: d.item_id, name: d.name, price: d.price, quantity: Math.min(MAX_QTY, q), note: note ?? c[d.item_id]?.note ?? '' }
    return n
  })
  return [cart, setQty, setCart]
}

function Dish({ d, cat, q, onOpen, onQty, badge = true }) {
  const out = !d.is_available
  return (
    // WCAG 4.1.2: the card is not a button (it contains the Add / stepper buttons); the dish name is the
    // keyboard and screen-reader way to open the details, the whole card stays clickable with a mouse or finger.
    <div className={`qs-dish${out ? ' out' : ''}`} onClick={() => onOpen(d)}>
      <DishPhoto src={d.thumb_url} category={cat} name={d.name} />
      <div className="flex-grow-1 min-w-0">
        <div className="nm"><button type="button" className="qs-dish-open" onClick={(e) => { e.stopPropagation(); onOpen(d) }}>{d.name}</button>
          {d.is_spicy && <> <span className="qs-spice" role="img" aria-label="Spicy"><I n="fire" /></span></>}</div>
        <div className="ds">{d.description}</div>
        {badge && d.is_best_seller && <div className="mt"><Badge tone="tea"><I n="star-fill" /> Best seller</Badge></div>}
        <div className="mt justify-content-between" onClick={(e) => e.stopPropagation()}>
          <span className="pr">{rm(d.price)}</span>
          {out ? <><Badge tone="neutral">Sold out today</Badge><button type="button" className="qs-add" disabled aria-label={`${d.name} is sold out`}><I n="plus-lg" /></button></>
            : q ? <Step q={q} max={q >= MAX_QTY} label={`Quantity of ${d.name}`} onDec={() => onQty(d, q - 1)} onInc={() => onQty(d, q + 1)} />
              : <button type="button" className="qs-add" aria-label={`Add ${d.name}`} onClick={() => onQty(d, 1)}><I n="plus-lg" /></button>}
        </div>
      </div>
    </div>
  )
}

function Detail({ d, cat, inCart, onClose, onAdd }) {
  const [q, setQ] = useState(inCart?.quantity || 1)
  const [note, setNote] = useState(inCart?.note || '')
  const [noteOpen, setNoteOpen] = useState(!!inCart?.note)
  const out = !d.is_available
  return (
    <Modal title={d.name} sheet onClose={onClose}
      foot={<Btn lg block dis={out} onClick={() => onAdd(q, note)}>{out ? 'Sold out today' : `Add to cart · ${rm(Number(d.price) * q)}`}</Btn>}>
      {d.photo_url && <DishPhoto src={d.photo_url} category={cat} name={d.name} cls="qs-ph wide" />}
      {(d.is_best_seller || d.is_spicy) && <div className="d-flex flex-wrap align-items-center gap-2">
        {d.is_best_seller && <Badge tone="tea"><I n="star-fill" /> Best seller</Badge>}
        {d.is_spicy && <span className="qs-spice"><I n="fire" /> Spicy</span>}</div>}
      {d.description && <div className="text-body-secondary">{d.description}</div>}
      {noteOpen ? <textarea className="form-control" rows={2} maxLength={100} aria-label="Note for the kitchen" value={note}
        onChange={(e) => setNote(e.target.value)} placeholder="For example less spicy" />
        : <Btn kind="link" i="plus-lg" c="align-self-start px-0" onClick={() => setNoteOpen(true)}>Add a note for the kitchen</Btn>}
      <div className="d-flex align-items-center justify-content-between"><span className="fs-4 fw-bold">{rm(d.price)}</span>
        <Step q={q} min={q <= 1} max={q >= MAX_QTY} onDec={() => setQ(q - 1)} onInc={() => setQ(q + 1)} /></div>
    </Modal>
  )
}

export default function CustomerMenu() {
  const { token } = useParams()
  usePaidRedirect()                       // this phone's table was paid at the counter → receipt
  const mine = usePolling(() => pub.get('/api/public/table-orders', { table_token: token }), [token], { interval: 15000 })
  const sent = (mine.data?.orders || []).filter((o) => o.status !== 'Rejected' && o.status !== 'Cancelled').length
  const menu = useLoad(() => pub.get('/api/public/menu', { table_token: token }), [token])
  const call = usePolling(() => pub.get('/api/public/service-requests', { table_token: token }), [token])
  const [cart, setQty] = useCart(token)
  const [q, setQ] = useState('')
  const [chip, setChip] = useState('popular')
  const [open, setOpen] = useState(null)
  const refs = useRef({})
  const chipsRef = useRef(null)
  // the chips stick just under the customer header, whose height depends on the text size (#37)
  useEffect(() => {
    const h = document.querySelector('.dev.app > .qs-chd')
    if (!h || !chipsRef.current) return undefined
    const set = () => chipsRef.current?.style.setProperty('--chd-h', `${h.offsetHeight}px`)
    set()
    const ro = new ResizeObserver(set); ro.observe(h)
    return () => ro.disconnect()
  })

  const cats = menu.data?.categories || []
  const catOf = useMemo(() => Object.fromEntries(cats.flatMap((c) => c.dishes.map((d) => [d.item_id, c.name]))), [cats])
  const match = (d) => !q || d.name.toLowerCase().includes(q.trim().toLowerCase()) || (d.description || '').toLowerCase().includes(q.trim().toLowerCase())
  // #37: Popular is the top 3 only, and hidden while searching (the results are listed by category below)
  const byId = Object.fromEntries(cats.flatMap((c) => c.dishes).map((d) => [d.item_id, d]))
  const popular = q.trim() ? [] : (menu.data?.popular || []).map((i) => byId[i]).filter(Boolean)
  const lines = Object.values(cart)
  const count = lines.reduce((a, l) => a + l.quantity, 0)
  // the bar shows what the cart's Send order button shows: with service charge, SST and 5 sen rounding (#27)
  const rates = menu.data?.rates || { service_charge_rate: 0, sst_rate: 0 }
  const total = bill(lines.reduce((a, l) => a + Number(l.price) * l.quantity, 0), rates.service_charge_rate, rates.sst_rate).total

  // the highlighted chip follows the section under the chips while scrolling (#37)
  // A tapped chip stays highlighted until the person scrolls by hand: the last, short section (Drinks)
  // can't reach the top, so the scroll-spy would otherwise pick the one above it (#56)
  const tapped = useRef(false)
  useEffect(() => {
    let raf = 0
    const release = () => { tapped.current = false }
    const spy = () => {
      if (tapped.current) return
      cancelAnimationFrame(raf)
      raf = requestAnimationFrame(() => {
        const line = (chipsRef.current?.getBoundingClientRect().bottom || 0) + 24
        let cur = null, best = -Infinity           // the lowest section top that is above the line
        for (const [id, el] of Object.entries(refs.current)) {
          const top = el?.getBoundingClientRect().top
          if (top !== undefined && top <= line && top > best) { best = top; cur = id }
        }
        if (cur !== null) setChip(cur === 'popular' ? 'popular' : Number(cur))
      })
    }
    window.addEventListener('scroll', spy, { passive: true })
    const hand = ['wheel', 'touchstart', 'keydown', 'pointerdown']
    hand.forEach((e) => window.addEventListener(e, release, { passive: true, capture: true }))
    return () => {
      window.removeEventListener('scroll', spy); cancelAnimationFrame(raf)
      hand.forEach((e) => window.removeEventListener(e, release, { capture: true }))
    }
  }, [])
  if (menu.error?.status === 410) return <ExpiredQr />
  const label = menu.data?.table.label
  const called = call.data?.open
  const callWaiter = async () => {
    try { await pub.post('/api/public/service-requests', { table_token: token }) } catch { /* already open: the poll shows it */ }
    call.refresh()
  }
  // no chip is highlighted while a search is on: the list no longer matches one category (#37)
  const on = (id) => !q.trim() && chip === id
  const jump = (id) => {
    setChip(id); setQ('')
    setTimeout(() => { tapped.current = true })      // after the tap's own pointer event has released it
    const el = refs.current[id]
    // land the section just under the sticky header and chips
    const above = (document.querySelector('.dev.app > .qs-chd')?.offsetHeight || 0) + (chipsRef.current?.offsetHeight || 0) + 8
    if (el) window.scrollTo({ top: el.getBoundingClientRect().top + window.scrollY - above, behavior: 'smooth' })
  }
  const section = (id, title, dishes, sub, badge = true) => dishes.length > 0 && (
    <section key={id} ref={(el) => { refs.current[id] = el }} className="d-flex flex-column gap-2">
      {sub ? <div><h2 className="h-sec">{title}</h2>{sub}</div> : <h2 className="h-sec">{title}</h2>}
      <div className="qs-dishes">{dishes.map((d) => <Dish key={d.item_id} d={d} cat={catOf[d.item_id]} q={cart[d.item_id]?.quantity || 0}
        onOpen={setOpen} onQty={setQty} badge={badge} />)}</div>
    </section>
  )

  return (
    <CustomerPage
      head={<CustomerHeader sub={label ? `Table ${label}` : ''} call={called ? 'called' : !!label} onCall={callWaiter} />}
      bar={count > 0 && <Link to={`/t/${token}/cart`} className="qs-cartbar text-decoration-none"><span className="n">{count}</span>
        <span className="flex-grow-1">View cart</span><span>{rm(total)}</span></Link>}
      modal={open && <Detail d={open} cat={catOf[open.item_id]} inCart={cart[open.item_id]} onClose={() => setOpen(null)}
        onAdd={(n, note) => { setQty(open, n, note); setOpen(null) }} />}>
      <h1 className="visually-hidden">Menu{label ? `, table ${label}` : ''}</h1>
      {called && <Alert tone="primary" icon="bell-fill" title={`A waiter is coming to ${label}`} />}
      {sent > 0 && <Link to={`/t/${token}/orders`} className="qs-opt text-decoration-none text-body"><Tile icon="receipt" tone="tea" />
        <span className="flex-grow-1"><span className="d-block fw-semibold">Your orders ({sent})</span>
          <span className="d-block small text-body-secondary">See what you ordered and pay once for everything</span></span><I n="chevron-right" /></Link>}
      <div className="qs-search"><I n="search" /><input type="search" placeholder="Search nasi lemak, teh tarik…" aria-label="Search the menu" value={q} onChange={(e) => setQ(e.target.value)} /></div>
      <div ref={chipsRef} className="qs-chips qs-chips-stick">
        {[...(popular.length ? [{ id: 'popular', name: 'Popular', icon: 'star-fill' }] : []), ...cats.map((c) => ({ id: c.category_id, name: c.name, icon: dishIcon(c.name, '') }))].map((c) => (
          <button key={c.id} type="button" className={`qs-cat${on(c.id) ? ' on' : ''}`} aria-pressed={on(c.id)} onClick={() => jump(c.id)}>
            <Tile icon={c.icon} tone="tea" size="sm" />{c.name}</button>))}
      </div>
      {section('popular', 'Popular', popular, <div className="small text-body-secondary"><I n="star-fill" /> Most ordered in the last 30 days</div>, false)}
      {cats.map((c) => section(c.category_id, c.name, c.dishes.filter(match)))}
      {q.trim() && !cats.some((c) => c.dishes.some(match)) && (        // nothing matches: say so (#31)
        <div className="card"><div className="card-body d-flex flex-column align-items-center gap-2 text-center">
          <Tile icon="search" tone="gray" size="lg" /><div className="fw-semibold">No dishes match "{q.trim()}"</div>
          <div className="small text-body-secondary">Try another word, or browse the menu.</div>
          <Btn kind="outline-primary" onClick={() => setQ('')}>Clear search</Btn></div></div>)}
    </CustomerPage>
  )
}
