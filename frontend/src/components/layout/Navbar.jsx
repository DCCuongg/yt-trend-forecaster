import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth, useTheme } from '../../hooks/useAuth'
import { systemApi } from '../../services/api'
import { formatNumber } from '../../utils/format'

function HealthIndicator() {
  const [health, setHealth] = useState(null)

  useEffect(() => {
    let cancelled = false
    const load = () =>
      systemApi
        .health()
        .then((h) => !cancelled && setHealth(h))
        .catch(() => !cancelled && setHealth({ status: 'OFFLINE' }))
    load()
    const timer = setInterval(load, 60000)
    return () => {
      cancelled = true
      clearInterval(timer)
    }
  }, [])

  if (!health) return null
  const tone = health.status === 'HEALTHY' ? 'good' : health.status === 'DEGRADED' ? 'warning' : 'critical'
  const label = { HEALTHY: 'Hệ thống ổn định', DEGRADED: 'Hệ thống suy giảm', OFFLINE: 'Mất kết nối Backend' }[health.status] || health.status
  const down = Object.entries(health.checks || {})
    .filter(([, v]) => v?.status === 'DOWN')
    .map(([k]) => k)
  const title = [
    label,
    health.inference_mode && `Inference: ${health.inference_mode}`,
    down.length ? `Đang lỗi: ${down.join(', ')}` : null,
  ]
    .filter(Boolean)
    .join(' · ')

  return (
    <span className={`badge badge-${tone}`} title={title}>
      <span aria-hidden="true">{tone === 'good' ? '●' : tone === 'warning' ? '!' : '✕'}</span>
      <span className="hide-sm">{label}</span>
    </span>
  )
}

export default function Navbar({ onToggleSidebar }) {
  const { user, logout } = useAuth()
  const { theme, toggleTheme } = useTheme()

  return (
    <header className="navbar">
      <button type="button" className="icon-btn menu-btn" onClick={onToggleSidebar} aria-label="Mở menu">
        ☰
      </button>
      <div className="navbar-spacer" />
      <HealthIndicator />
      {user && (
        <Link to="/profile" className="quota-chip" title="Lượt dự báo còn lại">
          Quota: <strong>{formatNumber(user.remaining_quota)}</strong>/{formatNumber(user.prediction_quota)}
        </Link>
      )}
      <button
        type="button"
        className="icon-btn"
        onClick={toggleTheme}
        aria-label={theme === 'dark' ? 'Chuyển sang giao diện sáng' : 'Chuyển sang giao diện tối'}
        title={theme === 'dark' ? 'Giao diện sáng' : 'Giao diện tối'}
      >
        {theme === 'dark' ? '☀' : '☾'}
      </button>
      {user && (
        <div className="user-menu">
          <span className="avatar" aria-hidden="true">
            {(user.first_name || user.username || '?').charAt(0).toUpperCase()}
          </span>
          <span className="hide-sm">{user.username}</span>
          <button type="button" className="btn btn-ghost btn-sm" onClick={logout}>
            Đăng xuất
          </button>
        </div>
      )}
    </header>
  )
}
