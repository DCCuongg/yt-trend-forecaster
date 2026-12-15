import { NavLink } from 'react-router-dom'

const NAV_ITEMS = [
  { to: '/reports', label: 'Báo cáo dự báo', icon: '▤', level: 'Level 1' },
  { to: '/trends', label: 'Xu hướng nóng', icon: '▲', level: 'Level 1' },
  { to: '/topics', label: 'Danh mục chủ đề', icon: '#', level: 'Level 1' },
  { to: '/models', label: 'So sánh mô hình', icon: '≡', level: 'Level 1' },
  { to: '/advisor', label: 'Tư vấn kênh & ngách', icon: '◎', level: 'Level 2' },
  { to: '/profile', label: 'Tài khoản', icon: '◉' },
]

export default function Sidebar({ open, onNavigate }) {
  return (
    <aside className={`sidebar ${open ? 'open' : ''}`.trim()} aria-label="Điều hướng chính">
      <div className="brand">
        <span className="brand-mark" aria-hidden="true">▲</span>
        <div>
          <div className="brand-name">YT Trend Forecaster</div>
          <div className="brand-sub">Dự báo xu hướng YouTube</div>
        </div>
      </div>
      <nav>
        <ul className="nav-list">
          {NAV_ITEMS.map((item) => (
            <li key={item.to}>
              <NavLink to={item.to} className="nav-link" onClick={onNavigate}>
                <span className="nav-icon" aria-hidden="true">{item.icon}</span>
                <span className="nav-label">{item.label}</span>
                {item.level && <span className="nav-level">{item.level}</span>}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
      <p className="sidebar-foot">Đồ án môn Công Nghệ Dữ Liệu Lớn</p>
    </aside>
  )
}
