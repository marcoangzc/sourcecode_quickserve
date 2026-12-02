// Bill maths for screens that show a total before the server has one (the cart).
// Same order of operations and rounding as backend/app/services/billing.py; the server's numbers win.
// Everything is done in whole sen (integers) so 2.135 rounds half-up to 2.14 like Python's Decimal,
// instead of 2.13 from binary floating point.
const sen = (x) => Math.round(Number(x) * 100)
const bp = (rate) => Math.round(Number(rate) * 100)                  // 10% → 1000 basis points
const pct = (amountSen, rateBp) => Math.floor((amountSen * rateBp + 5000) / 10000)   // ROUND_HALF_UP to 1 sen

export function bill(subtotal, scRate, sstRate, discount = 0) {
  const sub = sen(subtotal)
  const disc = Math.min(sen(discount), sub)
  const d = sub - disc
  const sc = pct(d, bp(scRate))
  const sst = pct(d + sc, bp(sstRate))
  const billTotal = d + sc + sst
  const total = Math.floor((billTotal + 2) / 5) * 5                   // nearest 5 sen (API.md §13): .x1 .x2 down, .x3 .x4 up
  return { subtotal: sub / 100, discount: disc / 100, service_charge: sc / 100, sst: sst / 100,
    bill_total: billTotal / 100, rounding: (total - billTotal) / 100, total: total / 100 }
}
