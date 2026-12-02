// Board: staff → take-payment (Cash with change, Expired voucher). FR-PY-01.
// The customer quotes the table number. The same panel is on the Tables page beside the grid.
import { useCallback, useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { get } from '../../api/client'
import PaymentPanel, { PaidPanel } from '../../components/PaymentPanel'
import { Alert, Field } from '../../components/lib'
import { usePolling } from '../../components/usePolling'
import { StaffPage, useStaffData } from '../../layout/frames'

export default function TakePayment() {
  const nav = useNavigate()
  const [params, setParams] = useSearchParams()
  const grid = usePolling(() => get('/api/tables/status'))
  const tables = (grid.data?.areas || []).flatMap((a) => a.tables).filter((t) => t.amount)
  const [table, setTable] = useState(params.get('table') || '')
  const [paid, setPaid] = useState(null)
  const { refreshLow } = useStaffData()
  const [notFound, setNotFound] = useState(false)
  // #51: an unknown table in ?table= is dropped from the URL; a paid table too, so Back from the receipt
  // does not come back to its empty bill
  const dropParam = useCallback(() => { if (params.get('table')) setParams({}, { replace: true }) }, [params, setParams])
  const missing = useCallback(() => { setNotFound(true); setTable(''); dropParam() }, [dropParam])
  useEffect(() => { if (!table && tables.length && !paid && !notFound) setTable(String(tables[0].table_id)) }, [tables, table, paid, notFound])
  const pick = (v) => { setNotFound(false); setTable(v) }
  const opts = tables.map((t) => ({ value: String(t.table_id), label: `${t.label} · ${t.area}` }))
  if (table && !notFound && !opts.some((o) => o.value === table)) {
    const t = (grid.data?.areas || []).flatMap((a) => a.tables).find((x) => String(x.table_id) === table)
    opts.unshift({ value: table, label: t ? `${t.label} · ${t.area}` : 'Selected table' })
  }
  return (
    <StaffPage title="Take payment" tab="Pay" act="Payments">
      {paid ? (
        <PaidPanel r={paid} onOpen={() => nav(`/r/${paid.receipt_token}`)} onDone={() => { setPaid(null); setTable(''); grid.refresh() }} />
      ) : (
        <>
          {notFound && <Alert tone="secondary" icon="search" title="Table not found" text="That table does not exist. Choose one from the list." />}
          <Field label="Table" value={table} onChange={pick} sel
            options={opts.length ? (table ? opts : [{ value: '', label: 'Choose a table' }, ...opts]) : [{ value: '', label: 'No table is waiting to pay' }]} />
          {table && <PaymentPanel key={table} tableId={table} onMissing={missing} onPaid={(r) => { refreshLow(); setPaid(r); dropParam() }} />}
        </>
      )}
    </StaffPage>
  )
}
