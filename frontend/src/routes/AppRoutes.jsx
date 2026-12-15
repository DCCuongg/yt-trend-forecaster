import { lazy, Suspense } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { LoadingBlock } from '../components/common/Loading'
import AppLayout from '../components/layout/AppLayout'
import LoginPage from '../pages/Auth/LoginPage'
import RegisterPage from '../pages/Auth/RegisterPage'
import NotFoundPage from '../pages/NotFoundPage'
import { GuestRoute, PrivateRoute } from './PrivateRoute'

// Tách bundle theo trang: Recharts chỉ tải khi mở trang có biểu đồ.
const ReportsPage = lazy(() => import('../pages/DashboardL1/ReportsPage'))
const ReportDetailPage = lazy(() => import('../pages/DashboardL1/ReportDetailPage'))
const TopicsPage = lazy(() => import('../pages/DashboardL1/TopicsPage'))
const TrendsPage = lazy(() => import('../pages/DashboardL1/TrendsPage'))
const ModelsPage = lazy(() => import('../pages/DashboardL1/ModelsPage'))
const ChannelAdvisorPage = lazy(() => import('../pages/ChannelAdvisorL2/ChannelAdvisorPage'))
const ProfilePage = lazy(() => import('../pages/Auth/ProfilePage'))

const page = (Component) => (
  <Suspense fallback={<LoadingBlock label="Đang tải trang…" />}>
    <Component />
  </Suspense>
)

export default function AppRoutes() {
  return (
    <Routes>
      <Route element={<GuestRoute />}>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/register" element={<RegisterPage />} />
      </Route>

      <Route element={<PrivateRoute />}>
        <Route element={<AppLayout />}>
          <Route index element={<Navigate to="/reports" replace />} />
          <Route path="/reports" element={page(ReportsPage)} />
          <Route path="/reports/:reportId" element={page(ReportDetailPage)} />
          <Route path="/topics" element={page(TopicsPage)} />
          <Route path="/trends" element={page(TrendsPage)} />
          <Route path="/models" element={page(ModelsPage)} />
          <Route path="/advisor" element={page(ChannelAdvisorPage)} />
          <Route path="/profile" element={page(ProfilePage)} />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Route>
    </Routes>
  )
}
