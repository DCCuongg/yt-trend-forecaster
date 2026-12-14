const compactFormatter = new Intl.NumberFormat('vi-VN', { notation: 'compact', maximumFractionDigits: 1 })
const fullFormatter = new Intl.NumberFormat('vi-VN')

/** 1284 -> "1.284"; 12_900_000 -> "12,9 Tr" khi compact=true. */
export function formatNumber(value, { compact = false } = {}) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '—'
  const n = Number(value)
  if (compact && Math.abs(n) >= 10000) return compactFormatter.format(n)
  return fullFormatter.format(Math.round(n))
}

/** Nhãn trục Y: đầy đủ dưới 10.000, compact từ 10.000 trở lên. */
export function formatAxisNumber(value) {
  return formatNumber(value, { compact: true })
}

export function formatPercent(value, { signed = false, digits = 1 } = {}) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '—'
  const n = Number(value)
  const text = `${n.toLocaleString('vi-VN', { maximumFractionDigits: digits, minimumFractionDigits: 0 })}%`
  return signed && n > 0 ? `+${text}` : text
}

/** "2026-10-20" -> "20/10/2026" (không đổi múi giờ vì ds là ngày thuần). */
export function formatDate(value, { short = false } = {}) {
  if (!value) return '—'
  const [y, m, d] = String(value).slice(0, 10).split('-')
  if (!y || !m || !d) return String(value)
  return short ? `${d}/${m}` : `${d}/${m}/${y}`
}

export function formatDateTime(value) {
  if (!value) return '—'
  const dt = new Date(value)
  if (Number.isNaN(dt.getTime())) return String(value)
  return dt.toLocaleString('vi-VN', { dateStyle: 'short', timeStyle: 'short' })
}

export function formatDuration(ms) {
  if (ms === null || ms === undefined) return '—'
  if (ms < 1000) return `${ms} ms`
  return `${(ms / 1000).toLocaleString('vi-VN', { maximumFractionDigits: 1 })} s`
}

/** Cộng `days` ngày vào chuỗi "YYYY-MM-DD", tính theo UTC để tránh lệch múi giờ. */
export function addDays(dateStr, days) {
  const [y, m, d] = dateStr.split('-').map(Number)
  const dt = new Date(Date.UTC(y, m - 1, d + days))
  return dt.toISOString().slice(0, 10)
}
