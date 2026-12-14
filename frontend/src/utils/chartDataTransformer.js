// Chuyển DTO chuỗi hợp nhất của Backend (SeriesStitcherService) thành dữ liệu cho Recharts.
// Mỗi điểm Backend: { ds, views, likes, comments, lower_bound, upper_bound, segment }.

const WEEKDAY_LABELS = ['T2', 'T3', 'T4', 'T5', 'T6', 'T7', 'CN']

function weekdayIndex(ds) {
  const [y, m, d] = ds.split('-').map(Number)
  const jsDay = new Date(Date.UTC(y, m - 1, d)).getUTCDay() // 0 = CN
  return (jsDay + 6) % 7 // 0 = Thứ 2
}

/**
 * Dữ liệu cho biểu đồ dự báo: tách `historical` và `forecast` thành 2 key riêng
 * để vẽ 2 đường, đồng thời nối điểm lịch sử cuối cùng vào đầu đường dự báo cho liền mạch.
 */
export function toForecastChartData(points = []) {
  const rows = points.map((p) => ({
    ds: p.ds,
    segment: p.segment,
    historical: p.segment === 'historical' ? p.views : null,
    forecast: p.segment === 'forecast' ? p.views : null,
    band:
      p.segment === 'forecast' && p.lower_bound != null && p.upper_bound != null
        ? [p.lower_bound, p.upper_bound]
        : null,
    lower: p.lower_bound,
    upper: p.upper_bound,
    views: p.views,
  }))

  const lastHistIdx = rows.findLastIndex((r) => r.segment === 'historical')
  const firstFcIdx = rows.findIndex((r) => r.segment === 'forecast')
  if (lastHistIdx < 0 || firstFcIdx !== lastHistIdx + 1) return rows

  const gap = daysBetween(rows[lastHistIdx].ds, rows[firstFcIdx].ds) - 1
  if (gap <= 0 || !isDaily(rows)) {
    // Liền ngày: nối điểm lịch sử cuối vào đầu đường dự báo cho liền mạch
    rows[lastHistIdx] = { ...rows[lastHistIdx], forecast: rows[lastHistIdx].historical }
    return rows
  }
  // Có khoảng trống (mốc dự báo sau ngày dữ liệu cuối): chèn đủ các ngày trống để trục thời gian
  // hiện đúng độ dài khoảng trống, và không nối hai đường qua khoảng không có dữ liệu.
  const blanks = Array.from({ length: gap }, (_, i) => ({
    ds: shiftDay(rows[lastHistIdx].ds, i + 1),
    segment: 'gap',
    historical: null,
    forecast: null,
    band: null,
    lower: null,
    upper: null,
    views: null,
  }))
  return [...rows.slice(0, firstFcIdx), ...blanks, ...rows.slice(firstFcIdx)]
}

function toUtc(ds) {
  const [y, m, d] = ds.split('-').map(Number)
  return Date.UTC(y, m - 1, d)
}

function daysBetween(a, b) {
  return Math.round((toUtc(b) - toUtc(a)) / 86400000)
}

function shiftDay(ds, n) {
  return new Date(toUtc(ds) + n * 86400000).toISOString().slice(0, 10)
}

// Chuỗi theo tuần (gom 7 ngày) không chèn ngày trống
function isDaily(rows) {
  return rows.length < 2 || daysBetween(rows[0].ds, rows[1].ds) === 1
}

export function historicalOnly(points = []) {
  return points.filter((p) => p.segment === 'historical' && Number.isFinite(p.views))
}

/**
 * Hồ sơ mùa vụ theo tuần: lượt xem trung bình từng thứ so với trung bình chung
 * (`index`: 100 = trung bình; `deviation`: chênh lệch % so với trung bình). Tính trên dữ liệu lịch sử thật, không dùng điểm dự báo.
 */
export function weekdayProfile(points = []) {
  const hist = historicalOnly(points)
  if (hist.length < 14) return []
  const sums = Array(7).fill(0)
  const counts = Array(7).fill(0)
  hist.forEach((p) => {
    const idx = weekdayIndex(p.ds)
    sums[idx] += p.views
    counts[idx] += 1
  })
  const overall = hist.reduce((acc, p) => acc + p.views, 0) / hist.length
  if (!overall) return []
  return WEEKDAY_LABELS.map((label, idx) => ({
    weekday: label,
    avgViews: counts[idx] ? Math.round(sums[idx] / counts[idx]) : null,
    index: counts[idx] ? Math.round(((sums[idx] / counts[idx]) / overall) * 1000) / 10 : null,
    deviation: counts[idx] ? Math.round(((sums[idx] / counts[idx]) / overall - 1) * 1000) / 10 : null,
    days: counts[idx],
  }))
}

/**
 * Độ dốc xu hướng: % thay đổi của trung bình trượt 7 ngày so với 7 ngày trước đó.
 * Dương = chủ đề đang tăng tốc, âm = đang hạ nhiệt.
 */
export function slopeSeries(points = []) {
  const hist = historicalOnly(points)
  if (hist.length < 14) return []
  const out = []
  for (let i = 13; i < hist.length; i += 1) {
    const cur = hist.slice(i - 6, i + 1).reduce((a, p) => a + p.views, 0) / 7
    const prev = hist.slice(i - 13, i - 6).reduce((a, p) => a + p.views, 0) / 7
    out.push({
      ds: hist[i].ds,
      slope: prev > 0 ? Math.round(((cur - prev) / prev) * 1000) / 10 : null,
      rolling7: Math.round(cur),
    })
  }
  return out
}
