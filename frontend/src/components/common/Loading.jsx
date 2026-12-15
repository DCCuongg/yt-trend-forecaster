import Spinner from './Spinner'

export function LoadingBlock({ label = 'Đang tải dữ liệu…' }) {
  return (
    <div className="loading-block">
      <Spinner size={24} label={label} />
    </div>
  )
}

export function EmptyState({ title, description, action }) {
  return (
    <div className="empty-state">
      <p className="empty-title">{title}</p>
      {description && <p className="muted">{description}</p>}
      {action && <div className="empty-action">{action}</div>}
    </div>
  )
}

/** tone: info | good | warning | critical */
export function Alert({ tone = 'info', title, children, onClose }) {
  const icons = { info: 'ℹ', good: '✓', warning: '!', critical: '✕' }
  return (
    <div className={`alert alert-${tone}`} role={tone === 'critical' ? 'alert' : 'status'}>
      <span className="alert-icon" aria-hidden="true">{icons[tone]}</span>
      <div className="alert-body">
        {title && <strong>{title}</strong>}
        {children && <div>{children}</div>}
      </div>
      {onClose && (
        <button type="button" className="icon-btn" onClick={onClose} aria-label="Đóng thông báo">
          ×
        </button>
      )}
    </div>
  )
}
