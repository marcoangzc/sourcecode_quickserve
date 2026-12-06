// Board: owner → reports (Daily sales, History, Refund, Refund too large, Refunded record,
// Empty date range). FR-PY-02, FR-PY-03. Voids and refunds are never hidden.
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { get, post } from '../../api/client'
import { Alert, Badge, Btn, Emp, Field, I, Modal, Tbl, Tile, rm } from '../../components/lib'
import { fmtTime } from '../../components/format'
import { useLoad } from '../../components/usePolling'
import { StaffPage } from '../../layout/frames'

const R = { c: 'text-end' }
const TZ = 'Asia/Kuala_Lumpur'
const iso = (d) => d.toLocaleDateString('en-CA', { timeZone: TZ })
const addDays = (d, n) => new Date(d.getTime() + n * 86400000)
const dd = (s, opt) => new Date(`${s}T12:00:00+08:00`).toLocaleDateString('en-GB', { ...opt, timeZone: TZ }).replace('Sept', 'Sep').replace(',', '')
const span = (f, t) => {
  if (!f || !t) return '…'                          // a cleared date field (#23)
  if (f === t) return dd(f, { day: 'numeric', month: 'short', year: 'numeric' })
  const [a, b] = [new Date(`${f}T12:00:00+08:00`), new Date(`${t}T12:00:00+08:00`)]
  if (a.getMonth() === b.getMonth() && a.getFullYear() === b.getFullYear()) return `${a.getDate()} to ${dd(t, { day: 'numeric', month: 'short', year: 'numeric' })}`
  return `${dd(f, { day: 'numeric', month: 'short' })} to ${dd(t, { day: 'numeric', month: 'short', year: 'numeric' })}`
}

// forReports: the Reports page swaps "Last 30 days" for "This month" and "This year", so the
// chart can be read by day, week, month or year. Transactions keeps the original list.
function presets(forReports = false) {
  const now = new Date()
  const t = iso(now)
  const y = iso(addDays(now, -1))
  const w = iso(addDays(now, -6))
  const m = iso(addDays(now, -29))
  const ms = `${t.slice(0, 8)}01`                   // 1st of this month
  const ys = `${t.slice(0, 4)}-01-01`               // 1 January this year
  return [
    { value: 'today', label: `Today · ${span(t, t)}`, from: t, to: t },
    { value: 'yesterday', label: `Yesterday · ${span(y, y)}`, from: y, to: y },
    { value: 'week', label: `Last 7 days · ${span(w, t)}`, from: w, to: t },
    ...(forReports
      ? [{ value: 'thismonth', label: `This month · ${span(ms, t)}`, from: ms, to: t },
          { value: 'thisyear', label: `This year · ${span(ys, t)}`, from: ys, to: t }]
      : [{ value: 'month', label: `Last 30 days · ${span(m, t)}`, from: m, to: t }]),
    { value: 'custom', label: 'Custom' },
  ]
}

function useRange(initial, forReports = false) {
  const opts = presets(forReports)
  const [which, setWhich] = useState(initial)
  const [custom, setCustom] = useState({ from: opts[0].from, to: opts[0].to })
  const o = opts.find((x) => x.value === which)
  const range = which === 'custom' ? custom : { from: o.from, to: o.to }
  return { opts, which, setWhich, range, custom, setCustom }
}

// Custom range problems go next to the date they are about (#54): an empty date is caught here,
// "To before From" comes from the server as fields.to
const rangeErrs = (r, error) => (r.which !== 'custom' ? error?.fields || {}
  : !r.custom.from ? { from: 'Choose a start date.' } : !r.custom.to ? { to: 'Choose an end date.' } : error?.fields || {})
const pageError = (error) => error && !(error.fields && Object.keys(error.fields).length) && <Alert tone="danger" title={error.message} />

function Toolbar({ r, method, setMethod, onExport, errs = {} }) {
  const opts = r.opts.map((o) => (o.value === 'custom' && r.which === 'custom' ? { ...o, label: r.custom.from && r.custom.to ? `Custom · ${span(r.custom.from, r.custom.to)}` : 'Custom' } : o))
  return (
    <div className="qs-toolbar">
      <div style={{ width: 260 }}><Field value={r.which} onChange={r.setWhich} sel aria="Date range" options={opts} /></div>
      {r.which === 'custom' && <><Field value={r.custom.from} onChange={(v) => r.setCustom((c) => ({ ...c, from: v }))} type="date" aria="From" err={errs.from} />
        <Field value={r.custom.to} onChange={(v) => r.setCustom((c) => ({ ...c, to: v }))} type="date" aria="To" err={errs.to} /></>}
      <div style={{ width: 220 }}><Field value={method} onChange={setMethod} sel aria="Payment method"
        options={[{ value: '', label: 'All payment methods' }, { value: 'Card', label: 'Card' }, { value: 'EWallet', label: 'E-wallet' }, { value: 'OnlineBanking', label: 'Online banking' }, { value: 'Cash', label: 'Cash' }]} /></div>
      <div className="ms-auto"><Btn kind="outline-secondary" sm onClick={onExport}>Export CSV</Btn></div>
    </div>
  )
}

function download(name, rows) {
  const csv = rows.map((r) => r.map((c) => `"${String(c ?? '').replace(/"/g, '""')}"`).join(',')).join('\n')
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }))
  a.download = name
  a.click()
}

// Chart.js is loaded only when the Reports page draws a chart, so other pages (and the customer's
// phone) do not download it.
const loadChart = () => import('chart.js').then(({ Chart, BarController, BarElement, LineController, LineElement, PointElement, CategoryScale, LinearScale, Tooltip, Filler }) => {
  Chart.register(BarController, BarElement, LineController, LineElement, PointElement, CategoryScale, LinearScale, Tooltip, Filler)
  return Chart
})

const GROUP_TEXT = { hour: 'by hour', day: 'by day', month: 'by month' }

// Sales chart. The server picks the grouping from the chosen range: one day → by hour,
// up to 62 days → by day, longer → by month (report_service._chart).
function SalesChart({ chart }) {
  const [type, setType] = useState('bar')
  const canvas = useRef(null)
  useEffect(() => {
    let c = null
    let gone = false
    loadChart().then((Chart) => {
      if (gone || !canvas.current) return
      const pts = chart.points
      c = new Chart(canvas.current, {
        type,
        data: { labels: pts.map((p) => p.label),
          datasets: [{ label: 'Sales (RM)', data: pts.map((p) => Number(p.revenue)), backgroundColor: type === 'bar' ? '#0d6efd' : 'rgba(13,110,253,.12)',
            borderColor: '#0d6efd', borderWidth: type === 'bar' ? 0 : 2, borderRadius: 6, fill: type === 'line', tension: 0.3, maxBarThickness: 36 }] },
        options: { responsive: true, maintainAspectRatio: false, interaction: { mode: 'index', intersect: false },
          plugins: { tooltip: { displayColors: false, callbacks: { label: (x) => [`Revenue: ${rm(pts[x.dataIndex].revenue)}`, `Bills: ${pts[x.dataIndex].bills}`] } } },
          scales: { x: { grid: { display: false }, ticks: { autoSkip: true, maxRotation: 0 } }, y: { beginAtZero: true, ticks: { callback: (v) => `RM${v}` } } } },
      })
    })
    return () => { gone = true; if (c) c.destroy() }
  }, [chart, type])
  return (
    <div className="card p-3">
      <div className="d-flex align-items-center gap-2 mb-2">
        <h2 className="fs-6 mb-0 flex-grow-1">Sales {GROUP_TEXT[chart.group]}</h2>
        {['bar', 'line'].map((t) => <button key={t} type="button" className={`qs-chip${type === t ? ' on' : ''}`} aria-pressed={type === t} onClick={() => setType(t)}>{t === 'bar' ? 'Bar' : 'Line'}</button>)}
      </div>
      <div style={{ position: 'relative', height: 260 }}><canvas ref={canvas} aria-label={`Sales ${GROUP_TEXT[chart.group]}`} role="img" /></div>
    </div>
  )
}

function Stat({ icon, tone, label, value, sub }) {
  return <div className="qs-stat"><Tile icon={icon} tone={tone} size="lg" /><div className="min-w-0"><span>{label}</span><b>{value}</b><span>{sub}</span></div></div>
}

export function DailySales() {
  const r = useRange('week', true)
  const [method, setMethod] = useState('')
  const { data, error, reload } = useLoad(() => (r.range.from && r.range.to ? get('/api/reports/daily-sales', { from: r.range.from, to: r.range.to, method }) : Promise.resolve(null)), [r.range.from, r.range.to, method])
  const exp = () => data && !data.empty && download(`daily-sales-${data.from}-${data.to}.csv`, [['Date', 'Bills', 'Revenue'], ...data.days.map((d) => [d.date, d.bills, d.revenue])])
  const plural = (n, a, b) => `${n} ${n === 1 ? a : b}`
  return (
    <StaffPage title="Reports" act="Reports" upd={false} sub={data ? span(data.from, data.to) : ''}>
      <Toolbar r={r} errs={rangeErrs(r, error)} method={method} setMethod={setMethod} onExport={exp} />
      {pageError(error)}
      {data?.empty && <div className="card"><Emp icon="graph-up" title={data.from === data.to ? `No sales on ${span(data.from, data.to)}` : `No sales between ${span(data.from, data.to).replace(' to ', ' and ')}`}
        text={data.first_sale ? `Sales start from ${dd(data.first_sale, { day: 'numeric', month: 'short', year: 'numeric' })}.` : 'No sales recorded yet.'} />
        <div className="text-center pb-4"><Btn kind="outline-primary" onClick={() => { r.setWhich('week'); reload() }}>Show last 7 days</Btn></div></div>}
      {data && !data.empty && <>
        <div className="d-flex gap-3">
          <Stat icon="wallet2" label="Revenue" value={rm(data.revenue)} sub={plural(data.bills, 'paid bill', 'paid bills')} />
          <Stat icon="receipt" label="Average bill" value={rm(data.average)} sub="After vouchers, with service charge and SST" />
          <Stat icon="slash-circle" tone="gray" label="Voids and refunds" value={rm(data.voids_refunds_amount)} sub={`${plural(data.voids, 'void', 'voids')}, ${plural(data.refunds, 'refund', 'refunds')}`} /></div>
        {data.chart && <SalesChart chart={data.chart} />}
        <div className="d-flex gap-3 align-items-start">
          <div className="flex-fill"><h2 className="fs-6 mb-2">Daily sales</h2>
            <Tbl heads={['Date', { h: 'Bills', ...R }, 'Revenue']} rows={data.days.map((d) => [dd(d.date, { weekday: 'short', day: 'numeric', month: 'short' }), d.bills,
              <div className="qs-barcell"><i style={{ width: `${d.pct * 1.6}px` }} />{rm(d.revenue)}</div>])} /></div>
          <div className="flex-fill d-flex flex-column gap-3">
            <div><h2 className="fs-6 mb-2">Revenue by payment method</h2>
              <Tbl heads={['Method', { h: 'Bills', ...R }, { h: 'Revenue', ...R }, { h: 'Share', ...R }]} rows={data.methods.map((m) => [m.method, m.bills, rm(m.revenue), m.share])} /></div>
            <div><h2 className="fs-6 mb-2">Best sellers, by quantity sold</h2>
              <Tbl heads={['Dish', { h: 'Sold', ...R }, { h: 'Revenue', ...R }]} rows={data.best_sellers.map((b) => [b.name, b.sold, rm(b.revenue)])} /></div>
          </div></div>
      </>}
    </StaffPage>
  )
}

function RefundForm({ t, onClose, onDone }) {
  const [full, setFull] = useState(false)
  const [amount, setAmount] = useState('')
  const [reason, setReason] = useState('')
  const [errs, setErrs] = useState({})
  const [blocked, setBlocked] = useState(null)       // e.g. 409: the payment gateway refused the refund (D61)
  const [busy, setBusy] = useState(false)
  const max = Number(t.refundable)
  // only amounts above 0 with at most 2 decimals; the label always shows exactly what is sent (#18)
  const okAmt = full || /^\d+(\.\d{1,2})?$/.test(amount.trim())
  const amt = full ? max : okAmt ? Number(amount) : 0
  const big = amt > max
  const go = async () => {
    setBlocked(null); setBusy(true)
    try { onDone(await post(`/api/transactions/${t.txn_id}/refund`, { amount: full ? max.toFixed(2) : amount.trim(), reason })) }
    catch (e) { if (e.fields && Object.keys(e.fields).length) setErrs(e.fields); else setBlocked(e) }
    finally { setBusy(false) }
  }
  return (
    <Modal title={`Refund ${t.receipt_no}`} w={480} onClose={onClose}
      foot={<><Btn kind="outline-secondary" onClick={onClose}>Cancel</Btn><Btn kind="danger" dis={big || !amt || busy} onClick={go}>{big || !amt ? 'Refund' : `Refund ${rm(amt)}`}</Btn></>}>
      {blocked && <Alert tone="danger" title={blocked.message} text={blocked.hint} />}
      <div className="d-flex justify-content-between"><span className="text-body-secondary">Paid by {t.method_text.toLowerCase()}</span><span className="fw-bold">{rm(t.total)}</span></div>
      <div className="qs-chipset">
        <button type="button" className={`qs-chip${full ? ' on' : ''}`} aria-pressed={full} onClick={() => setFull(true)}>Full {rm(max)}</button>
        <button type="button" className={`qs-chip${!full ? ' on' : ''}`} aria-pressed={!full} onClick={() => setFull(false)}>Part of the bill</button></div>
      {!full && <Field label="Refund amount" value={amount} onChange={(v) => { setAmount(v); setErrs({}) }} pre="RM" inputMode="decimal"
        err={big ? `Refund can't exceed ${rm(max)}.` : amount.trim() && !okAmt ? (/^\d*\.\d{3,}$/.test(amount.trim()) ? 'Use at most 2 decimal places.' : 'Enter an amount above RM0.00.') : errs.amount} />}
      <Field label="Reason" value={reason} onChange={(v) => { setReason(v); setErrs({}) }} err={errs.reason} maxLength={100} />
      <div className="small text-body-secondary"><I n={t.method === 'Cash' ? 'cash' : 'credit-card'} /> Goes back {t.method === 'Cash' ? 'as cash' : `to the ${t.method_text.toLowerCase()}`}</div>
    </Modal>
  )
}

export function TransactionHistory() {
  const nav = useNavigate()
  const r = useRange('today')
  const [method, setMethod] = useState('')
  const { data, error, reload } = useLoad(() => (r.range.from && r.range.to ? get('/api/transactions', { from: r.range.from, to: r.range.to, method }) : Promise.resolve(null)), [r.range.from, r.range.to, method])
  const [refund, setRefund] = useState(null)
  const [done, setDone] = useState(null)
  const rows = data?.transactions || []
  const exp = () => download(`transactions-${r.range.from}-${r.range.to}.csv`, [['Receipt', 'Paid at', 'Table', 'Method', 'Staff', 'Status', 'Total', 'Refunded'],
    ...rows.map((t) => [t.receipt_no, t.paid_at, t.table_label, t.method_text, t.staff, t.status, t.total, t.refund_amount])])
  return (
    <StaffPage title="Transactions" act="Transactions" sub={span(r.range.from, r.range.to)}
      modal={refund && <RefundForm t={refund} onClose={() => setRefund(null)} onDone={(x) => { setRefund(null); setDone(x); reload() }} />}>
      {done && <Alert tone={done.gateway_refund?.status === 'manual' ? 'warning' : 'primary'} icon="check-circle-fill"
        title={`${rm(done.refunded)} refunded to the ${done.method.toLowerCase()}`} text={done.gateway_refund?.message} />}
      <Toolbar r={r} errs={rangeErrs(r, error)} method={method} setMethod={setMethod} onExport={exp} />
      {pageError(error)}
      {data && rows.length === 0 && <div className="card"><Emp icon="receipt" title="No transactions in this range" text="Try another date range." /></div>}
      {rows.length > 0 && <Tbl heads={['Receipt', 'Time', 'Table', 'Method', 'Staff', 'Status', { h: 'Total', ...R }, { h: '', ...R }]} rows={rows.map((t) => {
        const voided = t.status === 'Voided'
        const status = voided ? <><Badge tone="neutral">Voided</Badge> <span className="small">by {t.voided_by}, {fmtTime(t.voided_at)}</span></>
          : t.status === 'Refunded' ? <><Badge tone="neutral">Refunded {rm(t.refund_amount)}</Badge> <span className="small">{t.refunded_by}, {fmtTime(t.refunded_at)}</span></>
            : <><Badge tone="brand">Paid</Badge>{t.split > 0 && <> <Badge tone="outline">Split {t.split}</Badge></>}</>
        return { key: t.txn_id, cls: voided ? 'qs-void' : '', c: [
          <a href={`/pay/tx/${t.txn_id}`} onClick={(e) => { e.preventDefault(); nav(`/pay/tx/${t.txn_id}`) }}>{t.receipt_no}</a>, fmtTime(t.paid_at), t.table_label, t.method_text, t.staff, status,
          voided ? <span className="amt">{rm(t.total)}</span> : <>{rm(t.total)}{Number(t.refund_amount) > 0 && <div className="small text-body-secondary">−{rm(t.refund_amount)}</div>}</>,
          voided ? '' : <Btn kind="outline-secondary" sm dis={Number(t.refundable) <= 0} onClick={() => { setDone(null); setRefund(t) }}>Refund</Btn>] }
      })} />}
      {rows.length > 0 && <div className="small text-body-secondary">{rows.length} {rows.length === 1 ? 'transaction' : 'transactions'}</div>}
    </StaffPage>
  )
}
