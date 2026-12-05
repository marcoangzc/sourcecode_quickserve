// Board: owner → reports (Daily sales, History, Refund, Refund too large, Refunded record,
// Empty date range). FR-PY-02, FR-PY-03. Voids and refunds are never hidden.
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  BarController, BarElement, CategoryScale, Chart, Filler,
  LinearScale, LineController, LineElement, PointElement, Tooltip,
} from 'chart.js'
import { get, post } from '../../api/client'
import { Alert, Badge, Btn, Emp, Field, I, Modal, Tbl, rm } from '../../components/lib'
import { fmtTime } from '../../components/format'
import { useLoad } from '../../components/usePolling'
import { StaffPage } from '../../layout/frames'
import './Reports.css'

Chart.register(BarController, BarElement, LineController, LineElement, PointElement, CategoryScale, LinearScale, Tooltip, Filler)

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

function presets() {
  const now = new Date()
  const t = iso(now)
  const y = iso(addDays(now, -1))
  const w = iso(addDays(now, -6))
  const m = iso(addDays(now, -29))
  return [
    { value: 'today', label: `Today · ${span(t, t)}`, from: t, to: t },
    { value: 'yesterday', label: `Yesterday · ${span(y, y)}`, from: y, to: y },
    { value: 'week', label: `Last 7 days · ${span(w, t)}`, from: w, to: t },
    { value: 'month', label: `Last 30 days · ${span(m, t)}`, from: m, to: t },
    { value: 'custom', label: 'Custom' },
  ]
}

function useRange(initial) {
  const opts = presets()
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

const MODES = [
  { id: 'day', label: 'Day (Hourly)' },
  { id: 'week', label: 'Week' },
  { id: 'month', label: 'Month' },
  { id: 'year', label: 'Year (Monthly)' },
]

function SalesChart({ series, chartType, mode }) {
  const canvasRef = useRef(null)
  const chartRef = useRef(null)

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (chartRef.current) chartRef.current.destroy()

    const isLine = chartType === 'line'
    const labels = series.map((s) => s.label)
    const revenues = series.map((s) => Number(s.revenue || 0))
    const billsArr = series.map((s) => s.bills || 0)
    const gradient = ctx.createLinearGradient(0, 0, 0, 280)
    gradient.addColorStop(0, 'rgba(13, 110, 253, 0.18)')
    gradient.addColorStop(1, 'rgba(13, 110, 253, 0.00)')

    chartRef.current = new Chart(ctx, {
      type: isLine ? 'line' : 'bar',
      data: {
        labels,
        datasets: [{
          label: 'Sales (RM)',
          data: revenues,
          backgroundColor: isLine ? gradient : '#0d6efd',
          hoverBackgroundColor: isLine ? gradient : '#0b5ed7',
          borderColor: '#0d6efd',
          borderWidth: isLine ? 2.5 : 0,
          borderRadius: isLine ? 0 : 8,
          borderSkipped: false,
          maxBarThickness: 38,
          fill: isLine,
          tension: 0.32,
          pointRadius: isLine ? 4 : 0,
          pointHoverRadius: isLine ? 6 : 0,
          pointBackgroundColor: '#ffffff',
          pointBorderColor: '#0d6efd',
          pointBorderWidth: 2.5,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: { display: false },
          tooltip: {
            backgroundColor: '#111827',
            titleColor: '#ffffff',
            bodyColor: '#e5e7eb',
            padding: 12,
            cornerRadius: 10,
            displayColors: false,
            callbacks: {
              label: (context) => {
                const idx = context.dataIndex
                const b = billsArr[idx] || 0
                return [`Revenue: ${rm(revenues[idx] || 0)}`, `Bills: ${b} paid ${b === 1 ? 'bill' : 'bills'}`]
              },
            },
          },
        },
        scales: {
          x: {
            grid: { display: false },
            border: { display: false },
            ticks: {
              color: '#6b7280',
              font: { size: 12 },
              maxRotation: 0,
              autoSkip: true,
              maxTicksLimit: mode === 'month' ? 12 : 16,
            },
          },
          y: {
            beginAtZero: true,
            border: { display: false },
            grid: { color: '#f0f2f5', drawTicks: false },
            ticks: { color: '#6b7280', padding: 8, font: { size: 12 }, callback: (val) => `RM${val}` },
          },
        },
      },
    })

    return () => {
      if (chartRef.current) {
        chartRef.current.destroy()
        chartRef.current = null
      }
    }
  }, [series, chartType, mode])

  return (
    <div style={{ position: 'relative', height: 300, width: '100%', marginTop: 16 }}>
      <canvas ref={canvasRef} />
    </div>
  )
}

export function DailySales() {
  const [mode, setMode] = useState('week')
  const [offset, setOffset] = useState(0)
  const [method, setMethod] = useState('')
  const [chartType, setChartType] = useState('bar')
  const [show24h, setShow24h] = useState(false)
  const [toast, setToast] = useState('')

  const { data, error } = useLoad(
    () => get('/api/reports/analytics', { mode, offset, method }),
    [mode, offset, method]
  )

  const plural = (n, a, b) => `${n} ${n === 1 ? a : b}`
  const visibleSeries = data
    ? (mode === 'day' && !show24h ? data.series.filter((pt) => pt.hour >= 8 && pt.hour <= 23) : data.series)
    : []

  const peakPoint = visibleSeries.reduce(
    (best, pt) => (Number(pt.revenue) > Number(best.revenue) ? pt : best),
    visibleSeries[0] || { label: '-', revenue: '0.00' }
  )
  const maxSeriesRev = Math.max(...visibleSeries.map((s) => Number(s.revenue || 0)), 0)

  const exportCsv = () => {
    if (!data) return
    const safeRange = data.header_range.replace(/[^a-zA-Z0-9]+/g, '_')
    const filename = `QuickServe_Report_${mode}_${safeRange}.csv`
    download(filename, [
      ['QuickServe POS Report', data.header_range],
      ['Mode', mode.toUpperCase()],
      ['Payment Filter', method || 'All'],
      [],
      ['Summary', 'Value'],
      ['Revenue', rm(data.revenue)],
      ['Paid Bills', data.bills],
      ['Average Bill', rm(data.average)],
      ['Voids and Refunds', rm(data.voids_refunds_amount)],
      [],
      [data.breakdown_col, 'Bills', 'Revenue (RM)'],
      ...visibleSeries.map((s) => [s.label, s.bills, Number(s.revenue).toFixed(2)]),
      [],
      ['Payment Method', 'Bills', 'Revenue (RM)', 'Share (%)'],
      ...data.methods.map((m) => [m.method, m.bills, Number(m.revenue).toFixed(2), `${m.share.toFixed(1)}%`]),
      [],
      ['Best Seller Dish', 'Quantity Sold', 'Revenue (RM)'],
      ...data.best_sellers.map((b) => [b.name, b.sold, Number(b.revenue).toFixed(2)]),
    ])
    setToast(`Exported ${filename}`)
    setTimeout(() => setToast(''), 2400)
  }

  const revNum = Number(data?.revenue || 0)
  const delta = data?.delta_pct

  return (
    <StaffPage
      title="Reports"
      act="Reports"
      upd={false}
      sub={data ? data.header_range : ''}
      head={
        <Btn kind="outline-secondary" sm onClick={exportCsv}>
          <I n="download" /> Export CSV
        </Btn>
      }
    >
      {/* Controls & Period Switcher */}
      <div className="qs-rep-controls">
        <div className="qs-rep-pillbar" role="tablist" aria-label="Time granularity">
          {MODES.map((m) => (
            <button
              key={m.id}
              type="button"
              className={`qs-rep-mode-btn${mode === m.id ? ' active' : ''}`}
              onClick={() => { setMode(m.id); setOffset(0) }}
            >
              {m.label}
            </button>
          ))}
        </div>

        <div className="qs-rep-pillbar">
          <button
            type="button"
            className="qs-rep-nav-btn"
            aria-label="Previous period"
            onClick={() => setOffset((o) => o - 1)}
          >
            <I n="chevron-left" />
          </button>
          <span className="qs-rep-period-label">{data ? data.nav_label : '…'}</span>
          <button
            type="button"
            className="qs-rep-nav-btn"
            aria-label="Next period"
            onClick={() => setOffset((o) => o + 1)}
          >
            <I n="chevron-right" />
          </button>
          {offset !== 0 && (
            <button type="button" className="qs-rep-jump-btn" onClick={() => setOffset(0)}>
              {mode === 'day' ? 'Today' : 'Current'}
            </button>
          )}
        </div>

        <select
          className="qs-rep-select"
          aria-label="Filter by payment method"
          value={method}
          onChange={(e) => setMethod(e.target.value)}
        >
          <option value="">All payment methods</option>
          <option value="Card">Card</option>
          <option value="EWallet">E-wallet</option>
          <option value="OnlineBanking">Online banking</option>
          <option value="Cash">Cash</option>
        </select>
      </div>

      {pageError(error)}

      {data && (
        <>
          {/* 3 KPI Summary Cards */}
          <div className="qs-rep-kpi-grid">
            <div className="qs-rep-card qs-rep-kpi-card">
              <div className="qs-rep-icon green"><I n="wallet2" /></div>
              <div className="min-w-0 flex-fill">
                <div className="d-flex flex-wrap align-items-center justify-content-between gap-2">
                  <span className="text-body-secondary" style={{ fontSize: 13, fontWeight: 500 }}>Revenue</span>
                  <span className={`qs-rep-delta ${revNum === 0 || delta == null ? 'flat' : delta >= 0 ? 'up' : 'down'}`}>
                    {revNum === 0 ? 'No sales yet' : delta == null ? '—' : `${delta >= 0 ? '+' : ''}${delta.toFixed(1)}% vs prev`}
                  </span>
                </div>
                <div className="fw-bold fs-4 text-dark" style={{ fontVariantNumeric: 'tabular-nums' }}>{rm(data.revenue)}</div>
                <div className="text-body-secondary" style={{ fontSize: 13 }}>{plural(data.bills, 'paid bill', 'paid bills')}</div>
              </div>
            </div>

            <div className="qs-rep-card qs-rep-kpi-card">
              <div className="qs-rep-icon blue"><I n="receipt" /></div>
              <div className="min-w-0 flex-fill">
                <div className="text-body-secondary" style={{ fontSize: 13, fontWeight: 500 }}>Average bill</div>
                <div className="fw-bold fs-4 text-dark" style={{ fontVariantNumeric: 'tabular-nums' }}>{rm(data.average)}</div>
                <div className="text-body-secondary" style={{ fontSize: 13 }}>After vouchers, with service charge and SST</div>
              </div>
            </div>

            <div className="qs-rep-card qs-rep-kpi-card">
              <div className="qs-rep-icon slate"><I n="slash-circle" /></div>
              <div className="min-w-0 flex-fill">
                <div className="text-body-secondary" style={{ fontSize: 13, fontWeight: 500 }}>Voids and refunds</div>
                <div className="fw-bold fs-4 text-dark" style={{ fontVariantNumeric: 'tabular-nums' }}>{rm(data.voids_refunds_amount)}</div>
                <div className="text-body-secondary" style={{ fontSize: 13 }}>
                  {`${plural(data.voids, 'void', 'voids')}, ${plural(data.refunds, 'refund', 'refunds')}`}
                </div>
              </div>
            </div>
          </div>

          {/* Sales Overview Graph Card */}
          <div className="qs-rep-card p-4">
            <div className="d-flex flex-wrap align-items-start justify-content-between gap-3">
              <div>
                <h2 className="fs-6 fw-bold mb-1">{data.chart_title}</h2>
                <div className="text-body-secondary" style={{ fontSize: 12 }}>{data.chart_subtitle}</div>
              </div>
              <div className="d-flex flex-wrap align-items-center gap-2">
                <span className="qs-rep-peak">
                  <span className="qs-rep-peak-dot" style={Number(peakPoint.revenue) > 0 ? undefined : { background: '#6b7280' }} />
                  {Number(peakPoint.revenue) > 0 ? `Peak: ${peakPoint.label} · ${rm(peakPoint.revenue)}` : 'Peak: RM0.00'}
                </span>

                {mode === 'day' && (
                  <label className="qs-rep-24h">
                    <input
                      type="checkbox"
                      checked={show24h}
                      onChange={(e) => setShow24h(e.target.checked)}
                    />
                    <span>Show 24h</span>
                  </label>
                )}

                <div className="qs-rep-chart-toggle">
                  {['bar', 'line'].map((t) => (
                    <button
                      key={t}
                      type="button"
                      className={`qs-rep-chart-btn${chartType === t ? ' active' : ''}`}
                      onClick={() => setChartType(t)}
                    >
                      {t === 'bar' ? 'Bar' : 'Line'}
                    </button>
                  ))}
                </div>
              </div>
            </div>

            <SalesChart series={visibleSeries} chartType={chartType} mode={mode} />
          </div>

          {/* 50:50 Side-by-Side Row: Payment Method & Best Sellers */}
          <div className="qs-rep-two-col">
            <div>
              <h2 className="fs-6 fw-bold mb-2">Revenue by payment method</h2>
              <div className="qs-rep-table-wrap">
                <table className="qs-rep-table">
                  <thead>
                    <tr>
                      <th>Method</th>
                      <th className="text-end">Bills</th>
                      <th className="text-end">Revenue</th>
                      <th className="text-end">Share</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.methods.map((m) => {
                      const active = method === m.key
                      return (
                        <tr key={m.key} className={active ? 'is-filtered' : ''}>
                          <td>
                            <div className="d-flex align-items-center gap-2">
                              <span>{m.method}</span>
                              {active && <span className="qs-rep-filtered-pill">Filtered</span>}
                            </div>
                          </td>
                          <td className="text-end">{m.bills}</td>
                          <td className="text-end">{rm(m.revenue)}</td>
                          <td className="text-end">{m.share.toFixed(1)}%</td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            </div>

            <div>
              <h2 className="fs-6 fw-bold mb-2">Best sellers, by quantity sold</h2>
              <div className="qs-rep-table-wrap">
                <table className="qs-rep-table">
                  <thead>
                    <tr>
                      <th>Dish</th>
                      <th className="text-end">Sold</th>
                      <th className="text-end">Revenue</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.best_sellers.length === 0 ? (
                      <tr><td colSpan={3} className="text-center text-body-secondary py-4">No dishes sold in this period</td></tr>
                    ) : data.best_sellers.map((b) => (
                      <tr key={b.name}>
                        <td>{b.name}</td>
                        <td className="text-end">{b.sold}</td>
                        <td className="text-end">{rm(b.revenue)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>

          {/* Detailed Sales Breakdown Table */}
          <div>
            <h2 className="fs-6 fw-bold mb-2">{data.breakdown_title}</h2>
            <div className="qs-rep-table-wrap" style={{ maxHeight: 520, overflowY: 'auto' }}>
              <table className="qs-rep-table">
                <thead>
                  <tr>
                    <th style={{ width: 180 }}>{data.breakdown_col}</th>
                    <th className="text-end" style={{ width: 96 }}>Bills</th>
                    <th>Revenue</th>
                  </tr>
                </thead>
                <tbody>
                  {visibleSeries.map((row) => {
                    const rVal = Number(row.revenue || 0)
                    const pct = maxSeriesRev > 0 && rVal > 0 ? Math.max(4, Math.round((rVal / maxSeriesRev) * 100)) : 0
                    return (
                      <tr key={row.label}>
                        <td>{row.label}</td>
                        <td className="text-end">{row.bills}</td>
                        <td>
                          <div className="d-flex align-items-center gap-2">
                            {pct > 0 && <span className="qs-rep-bar" style={{ width: `${Math.min(pct, 100)}%`, maxWidth: 150 }} />}
                            <span className="fw-semibold">{rm(row.revenue)}</span>
                          </div>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}

      {toast && <div className="qs-rep-toast">{toast}</div>}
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
