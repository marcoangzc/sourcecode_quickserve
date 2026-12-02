// Board: owner → table-setup (List, Add or edit form, Print QR, Cannot remove). FR-TB-01..04.
import { useState } from 'react'
import { del, get, patch, post } from '../../api/client'
import QrImage from '../../components/QrImage'
import { Alert, Badge, Btn, Field, I, IconBtn, Modal, Tbl } from '../../components/lib'
import { fmtTime } from '../../components/format'
import { useLoad } from '../../components/usePolling'
import { StaffPage, useFrame } from '../../layout/frames'

const R = { c: 'text-end' }
const TONE = { 'Awaiting payment': 'brand', Free: 'outline', 'Waiting for food': 'wait' }
const QUEUE_LINK = `${window.location.origin}/q`

function replaced(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  return d.toDateString() === new Date().toDateString() ? `Replaced ${fmtTime(iso)}`
    : `Replaced ${d.getDate()} ${d.toLocaleDateString('en-GB', { month: 'short' })}`
}

function TableForm({ t, areas, onClose, onSaved }) {
  const [v, setV] = useState({ label: t?.label || '', capacity: t ? String(t.capacity) : '', area: t?.area || areas[0] || '' })
  const [errs, setErrs] = useState({})
  const set = (k) => (x) => { setV((s) => ({ ...s, [k]: x })); setErrs((e) => ({ ...e, [k]: undefined })) }
  const save = async () => {
    const body = { ...v, capacity: v.capacity === '' ? null : Number(v.capacity) }
    try { await (t ? patch(`/api/tables/${t.table_id}`, body) : post('/api/tables', body)); onSaved() }
    catch (e) { setErrs(e.fields || { label: e.message }) }
  }
  return (
    <Modal title={t ? `Edit table ${t.label}` : 'Add table'} w={440} onClose={onClose}
      foot={<><Btn kind="outline-secondary" onClick={onClose}>Cancel</Btn><Btn onClick={save}>Save table</Btn></>}>
      <div className="d-flex gap-3">
        <Field label="Table number" value={v.label} onChange={set('label')} err={errs.label} c="flex-fill" maxLength={10} />
        <Field label="Seats" value={v.capacity} onChange={set('capacity')} err={errs.capacity} type="number" c="flex-fill" />
      </div>
      <Field label="Dining area" value={v.area} onChange={set('area')} err={errs.area} sel options={areas.map((a) => ({ value: a, label: a }))} />
    </Modal>
  )
}

function PrintSheet({ tables, first = 'all', onClose }) {
  const [which, setWhich] = useState(first)
  const cards = which === 'queue' ? [{ key: 'q', link: QUEUE_LINK, label: 'Queue', line: 'Scan to join the queue' }]
    : tables.filter((t) => which === 'all' || String(t.table_id) === which)
      .map((t) => ({ key: t.table_id, link: t.qr_link, label: t.label, line: 'Scan to order and pay' }))
  const opts = [{ value: 'all', label: `All ${tables.length} tables` }, ...tables.map((t) => ({ value: String(t.table_id), label: t.label })),
    { value: 'queue', label: 'Queue QR for the door' }]
  return (
    <Modal title="Print QR codes" w={560} onClose={onClose}
      foot={<><Btn kind="outline-secondary" onClick={onClose}>Cancel</Btn><Btn i="printer" onClick={() => window.print()}>Print</Btn></>}>
      <div className="small text-body-secondary">One card per table. Any printer works.</div>
      <div className="qs-sheetprint qs-printme">
        {cards.map((c) => <div key={c.key}><QrImage value={c.link} size={120} alt={`QR code for ${c.label}`} />
          <div className="fs-4 fw-bold">{c.label}</div><div className="small">{c.line}</div></div>)}
      </div>
      <Field label="Tables to print" value={which} onChange={setWhich} sel options={opts} />
    </Modal>
  )
}

export default function TablesQr() {
  const { data, reload } = useLoad(() => get('/api/tables'))
  const [area, setArea] = useState('')
  const [q, setQ] = useState('')
  const [modal, setModal] = useState(null)       // {kind: 'add'|'edit'|'print'|'qr'|'remove'|'blocked', t, err}
  const tables = data || []
  const areas = [...new Set(tables.map((t) => t.area))]
  const largest = tables.reduce((m, t) => (!m || t.capacity > m.capacity ? t : m), null)
  const shown = tables.filter((t) => (!area || t.area === area) && (!q || t.label.toLowerCase().includes(q.trim().toLowerCase())))
  const close = () => setModal(null)
  const saved = () => { close(); reload() }

  const [removing, setRemoving] = useState(false)
  const remove = async (t) => {
    if (removing) return
    setRemoving(true)
    try { await del(`/api/tables/${t.table_id}`); saved() }
    catch (e) { if (e.status === 404) saved(); else setModal({ kind: 'blocked', t, err: e }) }
    finally { setRemoving(false) }
  }

  const modals = {
    add: () => <TableForm areas={areas} onClose={close} onSaved={saved} />,
    edit: () => <TableForm t={modal.t} areas={areas} onClose={close} onSaved={saved} />,
    print: () => <PrintSheet tables={tables} onClose={close} />,
    qr: () => <PrintSheet tables={tables} first={String(modal.t.table_id)} onClose={close} />,
    remove: () => (
      <Modal title={`Remove ${modal.t.label}?`} w={460} onClose={close}
        foot={<><Btn kind="outline-secondary" onClick={close}>Cancel</Btn><Btn kind="danger" dis={removing} onClick={() => remove(modal.t)}>Remove</Btn></>}>
        <div>Its QR code stops working.</div></Modal>),
    blocked: () => (
      <Modal title={`${modal.t.label} cannot be removed`} w={460} onClose={close} foot={<Btn onClick={close}>Close</Btn>}>
        <Alert tone="danger" title={modal.err.message} text={modal.err.hint} /></Modal>),
  }

  // in the page head on the PC, in the bottom bar on the counter tablet and the phone (#46)
  const frame = useFrame()
  const actions = <><Btn kind="outline-secondary" i="printer" c="flex-fill" onClick={() => setModal({ kind: 'print' })}>Print QR codes</Btn>
    <Btn i="plus-lg" c="flex-fill" onClick={() => setModal({ kind: 'add' })}>Add table</Btn></>
  return (
    <StaffPage title="Tables & QR" act="Tables & QR"
      head={actions}
      bar={frame !== 'pc' && <div className="d-flex gap-2">{actions}</div>}
      modal={modal && modals[modal.kind]()}>
      <div className="qs-toolbar">
        <div style={{ width: 180 }}><Field value={area} onChange={setArea} sel aria="All areas"
          options={[{ value: '', label: 'All areas' }, ...areas.map((a) => ({ value: a, label: a }))]} /></div>
        <div style={{ width: 280 }}><Field value={q} onChange={setQ} ph="Search table number" pre={<I n="search" />} aria="Search table number" /></div>
        <div className="ms-auto small text-body-secondary">{tables.length} tables{largest && ` · Largest: ${largest.label}, ${largest.capacity} seats (queue limit)`}</div>
      </div>
      <Tbl empty={q.trim() ? `No table matches "${q.trim()}".` : area ? `No table in ${area}.` : 'No tables yet.'}
        heads={['Table', 'Area', 'Seats', 'Status', 'QR token', { h: '', ...R }]} rows={shown.map((t) => ({ key: t.table_id, c: [
        <b>{t.label}</b>, t.area, t.capacity, <Badge tone={TONE[t.live_status] || 'outline'}>{t.live_status}</Badge>,
        <span className="text-body-secondary">{replaced(t.qr_replaced_at)}</span>,
        <div className="d-flex gap-2 justify-content-end">
          <Btn kind="outline-secondary" sm i="qr-code" onClick={() => setModal({ kind: 'qr', t })}>QR</Btn>
          <IconBtn icon="pencil" label={`Edit ${t.label}`} onClick={() => setModal({ kind: 'edit', t })} />
          <IconBtn icon="trash" label={`Remove ${t.label}`} onClick={() => setModal({ kind: 'remove', t })} /></div>] }))} />
    </StaffPage>
  )
}
