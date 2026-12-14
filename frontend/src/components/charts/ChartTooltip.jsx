/** Tooltip dùng chung cho Recharts: chữ luôn dùng màu text, màu series chỉ ở ô vuông nhận diện. */
export default function ChartTooltip({ active, payload, label, labelFormatter, rows }) {
  if (!active || !payload?.length) return null
  const datum = payload[0]?.payload
  const items = rows ? rows(datum) : payload.map((p) => ({ color: p.color, name: p.name, value: p.value }))
  const visible = items.filter((it) => it && it.value !== null && it.value !== undefined && it.value !== '—')
  if (!visible.length) return null
  return (
    <div className="chart-tooltip">
      <div className="tooltip-label">{labelFormatter ? labelFormatter(label, datum) : label}</div>
      {visible.map((it) => (
        <div className="tooltip-row" key={it.name}>
          {it.color && <span className="tooltip-key" style={{ background: it.color }} aria-hidden="true" />}
          <span className="tooltip-name">{it.name}</span>
          <span className="tooltip-value">{it.value}</span>
        </div>
      ))}
    </div>
  )
}
