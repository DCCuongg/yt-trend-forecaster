/** Huy hiệu trạng thái: luôn có icon + chữ, không chỉ dựa vào màu. */
export default function StatusBadge({ map, value, fallbackLabel }) {
  const meta = map?.[value] || { label: fallbackLabel || value || '—', tone: 'neutral', icon: '•' }
  return (
    <span className={`badge badge-${meta.tone}`}>
      <span aria-hidden="true">{meta.icon}</span>
      {meta.label}
    </span>
  )
}
