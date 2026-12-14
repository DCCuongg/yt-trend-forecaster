/**
 * Ô chỉ số: label · value · delta (tùy chọn) · hint.
 * deltaTone: good | critical | neutral (hướng × tốt/xấu), luôn kèm mũi tên chứ không chỉ màu.
 */
export default function StatTile({ label, value, delta, deltaTone = 'neutral', hint }) {
  const arrow = deltaTone === 'good' ? '▲' : deltaTone === 'critical' ? '▼' : ''
  return (
    <div className="stat-tile">
      <div className="stat-label">{label}</div>
      <div className="stat-value">{value}</div>
      {delta && (
        <div className={`stat-delta delta-${deltaTone}`}>
          {arrow && <span aria-hidden="true">{arrow} </span>}
          {delta}
        </div>
      )}
      {hint && <div className="stat-hint">{hint}</div>}
    </div>
  )
}
