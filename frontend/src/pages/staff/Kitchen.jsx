// Board: staff → kitchen-view (Confirmed orders, Served with undo, Account menu, Not available,
// None waiting; Record waste is added in step 5). FR-OR-02/03. Polled every 5 s.
import { get, post } from '../../api/client'
import { Btn, I, Reward, useToast } from '../../components/lib'
import { usePolling } from '../../components/usePolling'
import { KitchenPage } from '../../layout/frames'
import WasteSheet from '../../components/WasteSheet'
import { useState } from 'react'
import { fmtDur } from '../../components/format'

// A redeemed reward is stored as its own order; on the wall it joins that table's ticket (board: T7).
function merge(orders) {
  const out = []
  for (const o of orders) {
    const reward = o.lines.every((l) => l.is_reward)
    const host = reward && [...out].reverse().find((t) => t.table_id === o.table_id)
    if (host) {
      // the same reward redeemed twice for this table is one line with the quantities added (#43)
      host.lines = host.lines.map((l) => ({ ...l }))
      for (const l of o.lines) {
        const same = host.lines.find((x) => x.item_id === l.item_id && x.is_reward === l.is_reward && (x.note || '') === (l.note || ''))
        if (same) same.quantity += l.quantity; else host.lines.push({ ...l })
      }
      host.ids.push(o.order_id)
    } else out.push({ ...o, ids: [o.order_id] })
  }
  return out
}

function Ticket({ o, late, onServed }) {
  return (
    <article className={`qs-ticketk${o.minutes >= late ? ' late' : ''}`}>
      <header><b>{o.table_label}</b><span>#{o.order_id}</span><span className="age">{fmtDur(o.minutes)}</span></header>
      <ul>{o.lines.map((l, k) => (
        <li key={`${l.item_id}-${l.is_reward}-${l.note || ''}-${k}`}><b>{l.quantity} ×</b>{l.name}{l.is_reward && <> <Reward /></>}{l.note && <em>{l.note}</em>}</li>))}</ul>
      <Btn i="check-lg" onClick={onServed}>Served</Btn>
    </article>
  )
}

export default function Kitchen() {
  const [waste, setWaste] = useState(false)
  const { data, refresh, setData } = usePolling(() => get('/api/kitchen/orders'))
  const [toast, show] = useToast()
  const orders = merge(data?.orders || [])
  const serve = async (o) => {
    setData((d) => ({ ...d, orders: d.orders.filter((x) => !o.ids.includes(x.order_id)) }))   // removed at once
    try {
      let r
      for (const id of o.ids) r = await post(`/api/orders/${id}/serve`)
      show(r.message, { seconds: r.undo_seconds, undo: async () => {
        // every order of the ticket is tried; one that can't go back (e.g. paid meanwhile) is reported,
        // not thrown (N1, QA run 2026-11-26)
        const failed = []
        for (const id of o.ids) {
          try { await post(`/api/orders/${id}/unserve`) } catch (e) { failed.push(e) }
        }
        refresh()
        if (failed.length) show(`Couldn't undo ${failed.length === o.ids.length ? 'this ticket' : `${failed.length} of its orders`}: ${failed[0].message}`,
          { error: true, seconds: 8 })        // a failure looks like one (#64)
      } })
    } catch { refresh() }
  }
  return (
    <KitchenPage count={`${orders.length} ${orders.length === 1 ? 'order' : 'orders'} waiting`} onWaste={() => setWaste(true)}
      modal={waste && <WasteSheet onClose={() => setWaste(false)} onDone={(m) => { setWaste(false); show(m) }} />}>
      {orders.map((o) => <Ticket key={o.order_id} o={o} late={data.late_minutes} onServed={() => serve(o)} />)}
      {data && orders.length === 0 && <div className="qs-kempty">No orders waiting<div>Confirmed orders appear here within 5 seconds.</div></div>}
      {toast(false)}
    </KitchenPage>
  )
}
