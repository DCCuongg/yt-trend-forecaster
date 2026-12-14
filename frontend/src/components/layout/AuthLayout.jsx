import { useTheme } from '../../hooks/useAuth'

/** Khung cho trang Đăng nhập / Đăng ký. */
export default function AuthLayout({ title, subtitle, children, footer }) {
  const { theme, toggleTheme } = useTheme()
  return (
    <div className="auth-shell">
      <button
        type="button"
        className="icon-btn auth-theme"
        onClick={toggleTheme}
        aria-label={theme === 'dark' ? 'Chuyển sang giao diện sáng' : 'Chuyển sang giao diện tối'}
      >
        {theme === 'dark' ? '☀' : '☾'}
      </button>
      <div className="auth-card card card-padded">
        <div className="brand auth-brand">
          <span className="brand-mark" aria-hidden="true">▲</span>
          <div>
            <div className="brand-name">YT Trend Forecaster</div>
            <div className="brand-sub">Dự báo vòng đời chủ đề thịnh hành trên YouTube</div>
          </div>
        </div>
        <h1 className="auth-title">{title}</h1>
        {subtitle && <p className="muted">{subtitle}</p>}
        {children}
        {footer && <div className="auth-footer">{footer}</div>}
      </div>
    </div>
  )
}
