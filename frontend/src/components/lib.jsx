// React versions of the helpers in design/src/lib.mjs. Each one returns the same
// Bootstrap 5 markup and class names as the board, so screens can be ported 1:1.
import { useEffect, useId, useRef, useState } from 'react'

export const I = ({ n, c = '' }) => <i className={`bi bi-${n}${c ? ' ' + c : ''}`} aria-hidden="true" />

// btn(label, kind, {lg, sm, block, c, dis, i})
export function Btn({ kind = 'primary', lg, sm, block, c, dis, i, type = 'button', children, ...rest }) {
  const cls = `btn btn-${kind}${lg ? ' btn-lg' : ''}${sm ? ' btn-sm' : ''}${block ? ' w-100' : ''}${c ? ' ' + c : ''}`
  return <button type={type} className={cls} disabled={!!dis} {...rest}>{i && <I n={i} c="me-2" />}{children}</button>
}

// A confirm button that runs once (#65): disabled with `busy` text from the first click until the action's
// promise settles. The ref also stops a second click that arrives before React re-renders (a double-click).
export function ActBtn({ onClick, busy = 'Working…', dis, children, ...rest }) {
  const [on, setOn] = useState(false)
  const lock = useRef(false)
  const alive = useRef(true)
  useEffect(() => { alive.current = true; return () => { alive.current = false } }, [])   // true again after StrictMode's test unmount
  const run = async (e) => {
    if (lock.current) return
    lock.current = true; setOn(true)
    try { await onClick?.(e) } finally { lock.current = false; if (alive.current) setOn(false) }
  }
  return <Btn {...rest} dis={dis || on} onClick={run} aria-busy={on || undefined}>{on ? busy : children}</Btn>
}

export const IconBtn = ({ icon, label, kind = 'outline-secondary', ...rest }) => (
  <button type="button" className={`btn btn-${kind} qs-icon-btn`} aria-label={label} {...rest}><I n={icon} /></button>
)

// Apple Settings style: each meaning has its own system colour (same map as lib.mjs)
const ICOL = { 'clipboard2-check': 'c-blue', 'journal-text': 'c-blue', 'grid-3x3-gap': 'c-teal', table: 'c-teal', people: 'c-orange', megaphone: 'c-orange', 'box-seam': 'c-brown', wallet2: 'c-green',
  receipt: 'c-blue', 'box-arrow-in-down': 'c-green', 'person-badge-fill': 'c-teal', 'star-fill': 'c-blue', 'egg-fried': 'c-orange', 'basket2-fill': 'c-teal',
  cookie: 'c-brown', 'cup-hot-fill': 'c-brown', 'cup-straw': 'c-blue', 'cake2-fill': 'c-mint', 'volume-up': 'c-blue', phone: 'c-blue', bell: 'c-orange', 'info-circle': 'c-blue' }
export function Tile({ icon, tone = '', size = '' }) {
  const t = (!tone || tone === 'tea') && ICOL[icon] ? ICOL[icon] : tone
  return <span className={`qs-tile${t ? ' ' + t : ''}${size ? ' ' + size : ''}`}><I n={icon} /></span>
}

export const Badge = ({ tone = 'neutral', children }) => <span className={`badge qs-b-${tone}`}>{children}</span>

// A dish redeemed with points: Reward tag and RM0.00
export const Reward = ({ price = true }) => (
  <><span className="badge qs-b-tea"><I n="gift-fill" /> Reward</span>{price && <> <span className="small text-body-secondary">RM0.00</span></>}</>
)

// field(label, value, {err, help, pre, suf, type, ph, dis, sel, c, aria})
export function Field({ label, value, onChange, err, help, pre, suf, type = 'text', ph, dis, sel, options, c = '', aria, inputMode, autoComplete, maxLength, autoCapitalize, id: given, inputRef, readOnly }) {
  const auto = useId()
  const id = given || auto
  const inv = err ? ' is-invalid' : ''
  // WCAG 1.3.1 / 3.3.1: the error and help text are read out with the field
  const desc = [err && `${id}-err`, help && `${id}-help`].filter(Boolean).join(' ') || undefined
  const a = { ...(label ? {} : { 'aria-label': aria }), 'aria-describedby': desc }
  const ctl = sel ? (
    <select className={`form-select${inv}`} id={id} value={value ?? ''} onChange={(e) => onChange?.(e.target.value)} disabled={dis}
      aria-invalid={err ? true : undefined} {...a}>
      {(options || []).map((o) => <option key={o.value} value={o.value} disabled={o.disabled}>{o.label}</option>)}
    </select>
  ) : (
    <input className={`form-control${inv}`} id={id} type={type} value={value ?? ''} placeholder={ph}
      onChange={(e) => onChange?.(e.target.value)} disabled={dis} inputMode={inputMode} autoComplete={autoComplete}
      maxLength={maxLength} autoCapitalize={autoCapitalize} readOnly={readOnly} ref={inputRef} aria-invalid={err ? true : undefined} {...a} />
  )
  const fb = err ? <div className="invalid-feedback d-block" id={`${id}-err`}>{err}</div> : null
  return (
    <div className={c}>
      {label && <label className="form-label" htmlFor={id}>{label}</label>}
      {pre || suf ? (
        <><div className={`input-group${err ? ' has-validation' : ''}`}>
          {pre && <span className="input-group-text">{pre}</span>}{ctl}{suf && <span className="input-group-text">{suf}</span>}
        </div>{fb}</>
      ) : <>{ctl}{fb}</>}
      {help && <div className="form-text" id={`${id}-help`}>{help}</div>}
    </div>
  )
}

export function Check({ label, on, onChange, type = 'checkbox', name, dis }) {
  const id = useId()
  return (
    <div className="form-check">
      <input className="form-check-input" type={type} id={id} name={name} checked={!!on} disabled={dis} onChange={(e) => onChange?.(e.target.checked)} />
      <label className="form-check-label" htmlFor={id}>{label}</label>
    </div>
  )
}

export const Toggle = ({ label, on, onChange, dis }) => (
  <div className="form-check form-switch mb-0">
    <input className="form-check-input" type="checkbox" role="switch" aria-label={label} checked={!!on} disabled={dis}
      onChange={(e) => onChange?.(e.target.checked)} />
  </div>
)

export const Kv = ({ a, b, cls = '' }) => (
  <div className={`d-flex justify-content-between gap-3${cls ? ' ' + cls : ''}`}><span>{a}</span><span className="text-nowrap">{b}</span></div>
)

const AICON = { danger: 'exclamation-triangle-fill', warning: 'clock', primary: 'check-circle-fill', secondary: 'info-circle' }
export const Alert = ({ tone, title, text, icon }) => (
  <div className={`alert alert-${tone} d-flex gap-2 mb-0`} role={tone === 'danger' ? 'alert' : 'status'}>
    <span className="qs-ai"><I n={icon || AICON[tone]} /></span>
    <div>{title && <div className="fw-semibold">{title}</div>}{text && <div className="small">{text}</div>}</div>
  </div>
)

export const Upd = () => <div className="qs-upd"><I n="arrow-repeat" /> Updated just now</div>

export const Step = ({ q, min, max, lg, label = 'Quantity', onDec, onInc }) => (
  <div className={`qs-step${lg ? ' lg' : ''}`} role="group" aria-label={label}>
    <button type="button" className="btn btn-link" aria-label={`Decrease ${label}`} disabled={!!min} onClick={onDec}><I n="dash-lg" /></button>
    <span aria-live="polite" aria-atomic="true">{q}</span>
    <button type="button" className="btn btn-link" aria-label={`Increase ${label}`} disabled={!!max} onClick={onInc}><I n="plus-lg" /></button>
  </div>
)

export const Emp = ({ icon, title, text }) => (
  <div className="qs-emp"><Tile icon={icon} tone="gray" size="lg" /><div className="fw-semibold fs-6">{title}</div><div className="small text-secondary">{text}</div></div>
)

// tbl(heads, rows): heads 'Name' or {h, c}; rows [cells] or {c: [cells], cls, key}
// `empty`: one line shown when there are no rows (e.g. "No ingredient matches "zzz"", #54)
export function Tbl({ heads, rows, empty }) {
  const hs = heads.map((h) => (typeof h === 'string' ? { h } : h))
  return (
    <div className="card overflow-hidden"><div className="table-responsive"><table className="table align-middle mb-0 qs-table">
      <thead><tr>{hs.map((h, j) => <th key={j} scope="col" className={h.c}>{h.h}</th>)}</tr></thead>
      <tbody>{rows.map((r, k) => {
        const cells = r.c || r
        return <tr key={r.key ?? k} className={r.cls || undefined}>{cells.map((c, j) => <td key={j} className={hs[j].c}>{c}</td>)}</tr>
      })}
      {rows.length === 0 && empty && <tr><td colSpan={hs.length} className="text-center text-body-secondary py-4 qs-wrap">{empty}</td></tr>}</tbody>
    </table></div></div>
  )
}

// mod(title, body, foot, w) inside the overlay; sheet = bottom sheet on phones
export function Modal({ title, children, foot, w = 480, sheet, onClose }) {
  const ref = useRef(null)
  const opened = useRef(Date.now())   // the 2nd click of a double-click that opened it must not close it
  const titleId = useId()
  useEffect(() => {
    const prev = document.activeElement
    const key = (e) => {
      if (e.key === 'Escape') onClose?.()
      // WCAG 2.4.3: keep Tab inside the open dialog (aria-modal)
      if (e.key === 'Tab' && ref.current) {
        const f = [...ref.current.querySelectorAll('a[href],button:not([disabled]),input:not([disabled]):not([type=hidden]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])')]
          .filter((el) => el.offsetParent !== null)
        if (!f.length) return
        const first = f[0], last = f[f.length - 1]
        if (e.shiftKey && (document.activeElement === first || !ref.current.contains(document.activeElement))) { e.preventDefault(); last.focus() }
        else if (!e.shiftKey && (document.activeElement === last || !ref.current.contains(document.activeElement))) { e.preventDefault(); first.focus() }
      }
    }
    document.addEventListener('keydown', key)
    setTimeout(() => ref.current?.querySelector('input,select,textarea,.modal-footer .btn-primary,button:not(.btn-close)')?.focus(), 20)
    return () => { document.removeEventListener('keydown', key); prev?.focus?.() }
  }, [onClose])
  return (
    <div className={`qs-overlay${sheet ? ' qs-sheet' : ''}`} onMouseDown={(e) => { if (e.target === e.currentTarget && Date.now() - opened.current > 400) onClose?.() }}>
      <div className="modal-content qs-modal" style={{ width: w }} role="dialog" aria-modal="true" aria-labelledby={titleId} ref={ref}>
        <div className="modal-header"><h2 className="modal-title fs-5" id={titleId}>{title}</h2>
          <button type="button" className="btn-close" aria-label="Close" onClick={onClose} /></div>
        <div className="modal-body d-flex flex-column gap-3">{children}</div>
        {foot && <div className="modal-footer">{foot}</div>}
      </div>
    </div>
  )
}

// WCAG 4.1.2: real tabs (role=tab + aria-selected), arrow keys move between them
export const Tabs = ({ labels, active = 0, onChange }) => {
  const key = (e, j) => {
    const n = labels.length
    const to = e.key === 'ArrowRight' ? (j + 1) % n : e.key === 'ArrowLeft' ? (j - 1 + n) % n : e.key === 'Home' ? 0 : e.key === 'End' ? n - 1 : null
    if (to === null) return
    e.preventDefault(); onChange?.(to)
    e.currentTarget.closest('[role=tablist]')?.querySelectorAll('[role=tab]')[to]?.focus()
  }
  return (
    <ul className="nav nav-underline qs-tabs" role="tablist">
      {labels.map((l, j) => (
        <li className="nav-item" key={j} role="presentation">
          <button type="button" className={`nav-link${j === active ? ' active' : ''}`} role="tab" aria-selected={j === active}
            tabIndex={j === active ? 0 : -1} onClick={() => onChange?.(j)} onKeyDown={(e) => key(e, j)}>{l}</button>
        </li>
      ))}
    </ul>
  )
}

// Merchant photo in the board's photo box (qs-ph / qs-ph sm / qs-ph wide / qs-photo); fades in.
export function Photo({ src, alt, cls = 'qs-ph' }) {
  const [ok, setOk] = useState(false)
  return <span className={cls}><img src={src} alt={alt} loading="lazy" decoding="async" className={`qs-img${ok ? ' ok' : ''}`} onLoad={() => setOk(true)} /></span>
}

export const rm = (v) => `RM${Number(v ?? 0).toLocaleString('en-MY', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`

// Toast with Undo (board: qs-toast, "ph" variant on phones)
export function useToast() {
  const [t, setT] = useState(null)
  const timer = useRef(null)
  // `error`: a failure – warning icon, red, and role="alert" so it is announced at once (#64)
  const show = (text, { undo, seconds = 4, icon, error = false } = {}) => {
    clearTimeout(timer.current)
    setT({ text, undo, icon: icon || (error ? 'exclamation-triangle-fill' : 'check-circle-fill'), error })
    timer.current = setTimeout(() => setT(null), seconds * 1000)
  }
  useEffect(() => () => clearTimeout(timer.current), [])
  const node = (ph) => t && (
    <div className={`qs-toast${ph ? ' ph' : ''}${t.error ? ' err' : ''}`} role={t.error ? 'alert' : 'status'}><span className="d-inline-flex align-items-center gap-2"><I n={t.icon} />{t.text}</span>{' '}
      {t.undo && <Btn kind="band" onClick={() => { clearTimeout(timer.current); setT(null); t.undo() }}>Undo</Btn>}</div>
  )
  return [node, show]
}
