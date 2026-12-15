// Nhãn xu hướng từ /topics/trends/ (notebook 08). Luôn kèm ký hiệu + chữ, không chỉ dựa vào màu.
const STYLE = {
  BURST: { tone: 'critical', icon: '✦' },
  HOT: { tone: 'warning', icon: '▲▲' },
  RISING: { tone: 'good', icon: '▲' },
  STABLE: { tone: 'neutral', icon: '●' },
  COOLING: { tone: 'info', icon: '▼' },
  FALLING: { tone: 'info', icon: '▼▼' },
  INACTIVE: { tone: 'neutral', icon: '○' },
}

export default function TrendBadge({ label, text }) {
  if (!label) return null
  const s = STYLE[label] || STYLE.STABLE
  return (
    <span className={`badge badge-${s.tone}`}>
      <span aria-hidden="true">{s.icon}</span>
      {text || label}
    </span>
  )
}
