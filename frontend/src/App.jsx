import { BrowserRouter } from 'react-router-dom'
import { AuthProvider } from './context/AuthContext'
import { DashboardFilterProvider } from './context/DashboardFilterContext'
import { ThemeProvider } from './context/ThemeContext'
import AppRoutes from './routes/AppRoutes'

export default function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <DashboardFilterProvider>
          <BrowserRouter>
            <AppRoutes />
          </BrowserRouter>
        </DashboardFilterProvider>
      </AuthProvider>
    </ThemeProvider>
  )
}
