// Display formats used on the board.

// Stock is stored in g, ml or piece; large amounts are shown as kg or L (Inventory note).
export function fmtQty(value, unit) {
  const n = Number(value)
  const trim = (x) => String(Number(x.toFixed(1)))
  if (unit === 'g' && Math.abs(n) >= 1000) return `${trim(n / 1000)} kg`
  if (unit === 'ml' && Math.abs(n) >= 1000) return `${trim(n / 1000)} L`
  if (unit === 'piece') return `${trim(n)} pcs`
  return `${trim(n)} ${unit}`
}

// "Tue 17 Nov 2026"
export const fmtDay = (d = new Date()) => d.toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric', timeZone: 'Asia/Kuala_Lumpur' }).replace(',', '').replace('Sept', 'Sep')

// "7:26 pm"
const TZ = 'Asia/Kuala_Lumpur'     // the restaurant's time, whatever the device is set to
export const fmtTime = (iso) => new Date(iso).toLocaleTimeString('en-MY', { hour: 'numeric', minute: '2-digit', hour12: true, timeZone: TZ })
  .replace(/\s?([AP])M/i, (_, p) => ` ${p.toLowerCase()}m`)

// "Today, 9:02 am" or "28 Sep 2026"
export function fmtWhen(iso) {
  if (!iso) return '–'
  const day = (x) => x.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: TZ })
  if (day(new Date(iso)) === day(new Date())) return `Today, ${fmtTime(iso)}`
  return day(new Date(iso)).replace('Sept', 'Sep')
}

// "1,240"
export const fmtInt = (n) => Number(n).toLocaleString('en')

// Category icon for a dish without a photo (board: CAT map in customer.mjs)
export function dishIcon(category = '', name = '') {
  const c = category.toLowerCase()
  const n = name.toLowerCase()
  if (c.includes('drink')) return /\b(ais|iced|ice)\b/.test(n) ? 'cup-straw' : 'cup-hot-fill'
  if (c.includes('noodle') || c.includes('mee')) return 'basket2-fill'
  if (c.includes('roti') || c.includes('bread')) return 'cookie'
  if (c.includes('dessert')) return 'cake2-fill'
  return 'egg-fried'
}

// Durations (#35): "45 min", "2 h 15 min", "2 d 1 h" instead of "2976 min"
export function fmtDur(min) {
  const m = Math.max(0, Math.floor(Number(min) || 0))
  if (m < 60) return `${m} min`
  const d = Math.floor(m / 1440), h = Math.floor((m % 1440) / 60), r = m % 60
  if (d) return h ? `${d} d ${h} h` : `${d} d`
  return r ? `${h} h ${r} min` : `${h} h`
}
// "just now", "12 min ago", "2 d 1 h ago"
export const fmtAgo = (min, now = 'just now') => (Number(min) < 1 ? now : `${fmtDur(min)} ago`)
// a table or order open this long is probably left over from an earlier day
export const STALE_MIN = 180
