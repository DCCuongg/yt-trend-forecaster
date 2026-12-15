/**
 * Đường lượt xem nhỏ (không trục) cho bảng. Ngày thiếu dữ liệu làm đứt đoạn đường, không nối qua.
 * Chấm ở điểm cuối để mắt neo vào giá trị mới nhất.
 */
export default function Sparkline({ values = [], width = 96, height = 26, label }) {
  const nums = values.filter((v) => Number.isFinite(v))
  if (nums.length < 2) return <span className="muted small">—</span>
  const min = Math.min(...nums)
  const max = Math.max(...nums)
  const pad = 3
  const x = (i) => pad + (i * (width - 2 * pad)) / (values.length - 1)
  const y = (v) => (max === min ? height / 2 : pad + (1 - (v - min) / (max - min)) * (height - 2 * pad))

  const segments = []
  let current = []
  values.forEach((v, i) => {
    if (Number.isFinite(v)) current.push(`${x(i).toFixed(1)},${y(v).toFixed(1)}`)
    else if (current.length) {
      segments.push(current)
      current = []
    }
  })
  if (current.length) segments.push(current)
  const lastIdx = values.map((v) => Number.isFinite(v)).lastIndexOf(true)

  return (
    <svg className="sparkline" width={width} height={height} role="img" aria-label={label}>
      {segments.map((pts, i) =>
        pts.length > 1 ? (
          <polyline key={i} points={pts.join(' ')} fill="none" stroke="var(--series-1)" strokeWidth="1.5" strokeLinejoin="round" />
        ) : null,
      )}
      <circle cx={x(lastIdx)} cy={y(values[lastIdx])} r="2.5" fill="var(--series-1)" />
    </svg>
  )
}
