import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { LoadingBlock } from '../components/common/Loading'
import { useAuth } from '../hooks/useAuth'

/** Chặn trang cần đăng nhập; lưu lại đường dẫn để quay về sau khi đăng nhập. */
export function PrivateRoute() {
  const { isAuthenticated, initializing } = useAuth()
  const location = useLocation()
  if (initializing) return <LoadingBlock label="Đang khôi phục phiên đăng nhập…" />
  if (!isAuthenticated) return <Navigate to="/login" replace state={{ from: location }} />
  return <Outlet />
}

/** Trang khách (login/register): đã đăng nhập thì chuyển thẳng vào Dashboard. */
export function GuestRoute() {
  const { isAuthenticated, initializing } = useAuth()
  if (initializing) return <LoadingBlock label="Đang khôi phục phiên đăng nhập…" />
  if (isAuthenticated) return <Navigate to="/reports" replace />
  return <Outlet />
}
