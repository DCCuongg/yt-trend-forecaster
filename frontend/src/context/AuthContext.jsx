import { useCallback, useEffect, useMemo, useState } from 'react'
import { authApi, setSessionExpiredHandler, tokenStorage } from '../services/api'
import { AuthContext } from './contexts'

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  // Chỉ cần "khởi tạo" khi đã có token lưu sẵn; nếu chưa có thì sẵn sàng ngay.
  const [initializing, setInitializing] = useState(() => Boolean(tokenStorage.getAccess()))
  const [sessionExpired, setSessionExpired] = useState(false)

  const refreshProfile = useCallback(async () => {
    const profile = await authApi.getProfile()
    setUser(profile)
    return profile
  }, [])

  // Khôi phục phiên đăng nhập từ token đã lưu
  useEffect(() => {
    if (!tokenStorage.getAccess()) return undefined
    let cancelled = false
    authApi
      .getProfile()
      .then((profile) => {
        if (!cancelled) setUser(profile)
      })
      .catch(() => {
        if (!cancelled) {
          tokenStorage.clear()
          setUser(null)
        }
      })
      .finally(() => {
        if (!cancelled) setInitializing(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    setSessionExpiredHandler(() => {
      setUser(null)
      setSessionExpired(true)
    })
    return () => setSessionExpiredHandler(null)
  }, [])

  const login = useCallback(async (username, password) => {
    const tokens = await authApi.login(username, password)
    tokenStorage.set(tokens)
    setSessionExpired(false)
    const profile = await authApi.getProfile()
    setUser(profile)
    return profile
  }, [])

  const register = useCallback(
    async (payload) => {
      await authApi.register(payload)
      return login(payload.username, payload.password)
    },
    [login],
  )

  const logout = useCallback(async () => {
    const refresh = tokenStorage.getRefresh()
    try {
      if (refresh) await authApi.logout(refresh)
    } catch {
      // Token có thể đã hết hạn: vẫn xóa phiên ở phía client.
    }
    tokenStorage.clear()
    setUser(null)
  }, [])

  const value = useMemo(
    () => ({
      user,
      isAuthenticated: Boolean(user),
      initializing,
      sessionExpired,
      login,
      register,
      logout,
      refreshProfile,
      setUser,
    }),
    [user, initializing, sessionExpired, login, register, logout, refreshProfile],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
