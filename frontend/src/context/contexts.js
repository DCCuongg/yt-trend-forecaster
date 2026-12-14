import { createContext } from 'react'

// Tách đối tượng Context ra file riêng để các file *.jsx chỉ export component (Fast Refresh).
export const AuthContext = createContext(null)
export const ThemeContext = createContext(null)
export const DashboardFilterContext = createContext(null)
