// "Has my table paid?" for the phone that sent an order.
// Sending an order gives the phone a ticket. After the bill is paid – online, or with cash or card at
// the counter – the table's QR code is replaced, so the old table pages would only say "QR expired".
// With the ticket the phone still finds its receipt and opens it.
//
// #45: the phone keeps the tickets of ALL the orders it sent (not only the last one). If its last order
// was rejected or cancelled, that order is never paid, but an earlier one is, and its receipt opens.
// A ticket is valid for 6 hours; the server answers 404 after that and the ticket is dropped.
import { useNavigate } from 'react-router-dom'
import { pub } from '../api/client'
import { usePolling } from './usePolling'

const KEY = 'qs_paid_tickets'
const OLD_KEY = 'qs_paid_ticket'          // one ticket, before #45
const MAX = 20

function read() {
  try {
    const list = JSON.parse(localStorage.getItem(KEY) || '[]')
    const old = localStorage.getItem(OLD_KEY)
    return Array.isArray(list) ? (old && !list.includes(old) ? [...list, old] : list) : []
  } catch { return [] }
}
function write(list) {
  try {
    localStorage.removeItem(OLD_KEY)
    if (list.length) localStorage.setItem(KEY, JSON.stringify(list.slice(-MAX))); else localStorage.removeItem(KEY)
  } catch { /* private mode */ }
}

export const saveTicket = (t) => { if (t) write([...read().filter((x) => x !== t), t]) }

export function usePaidRedirect() {
  const nav = useNavigate()
  const tickets = read()
  const key = tickets.join(',')
  return usePolling(async () => {
    if (!tickets.length) return null
    let last = null
    for (const t of [...tickets].reverse()) {          // newest first
      try {
        const r = await pub.get(`/api/public/payments/wait/${t}`)
        if (r.paid) {
          write([])                                     // this sitting is settled: its other tickets are done too
          nav(`/r/${r.receipt_token}`, { replace: true })
          return r
        }
        last = r
      } catch (e) {
        if (e.status === 404) write(read().filter((x) => x !== t))     // ticket too old
      }
    }
    return last
  }, [key], { enabled: tickets.length > 0 })
}

export const hasTicket = () => read().length > 0
