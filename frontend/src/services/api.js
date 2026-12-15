import axios from 'axios'
import { API_PATHS, STORAGE_KEYS } from '../constants'

const baseURL = import.meta.env.VITE_API_BASE_URL || ''

// ---------------------------------------------------------------------------
// Lưu trữ JWT (access + refresh) trong localStorage
// ---------------------------------------------------------------------------
export const tokenStorage = {
  getAccess: () => localStorage.getItem(STORAGE_KEYS.access),
  getRefresh: () => localStorage.getItem(STORAGE_KEYS.refresh),
  set({ access, refresh }) {
    if (access) localStorage.setItem(STORAGE_KEYS.access, access)
    if (refresh) localStorage.setItem(STORAGE_KEYS.refresh, refresh)
  },
  clear() {
    localStorage.removeItem(STORAGE_KEYS.access)
    localStorage.removeItem(STORAGE_KEYS.refresh)
  },
}

// AuthContext đăng ký hàm này để biết khi phiên đăng nhập hết hạn hẳn.
let onSessionExpired = () => {}
export function setSessionExpiredHandler(handler) {
  onSessionExpired = handler || (() => {})
}

const api = axios.create({
  baseURL,
  timeout: 30000,
  headers: { 'Content-Type': 'application/json' },
})

api.interceptors.request.use((config) => {
  const token = tokenStorage.getAccess()
  if (token && !config.skipAuth) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// Gom các request 401 đồng thời vào một lần gọi refresh duy nhất.
let refreshPromise = null

async function refreshAccessToken() {
  const refresh = tokenStorage.getRefresh()
  if (!refresh) throw new Error('NO_REFRESH_TOKEN')
  const { data } = await axios.post(`${baseURL}${API_PATHS.auth.refresh}`, { refresh })
  // SIMPLE_JWT bật ROTATE_REFRESH_TOKENS nên server trả về cả refresh mới.
  tokenStorage.set({ access: data.access, refresh: data.refresh })
  return data.access
}

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const original = error.config
    const status = error.response?.status
    const isAuthEndpoint = original?.url?.includes('/api/v1/auth/login/') ||
      original?.url?.includes('/api/v1/auth/refresh/')

    if (status === 401 && original && !original._retry && !original.skipAuth && !isAuthEndpoint) {
      original._retry = true
      try {
        refreshPromise = refreshPromise || refreshAccessToken()
        const newAccess = await refreshPromise
        original.headers.Authorization = `Bearer ${newAccess}`
        return api(original)
      } catch (refreshError) {
        tokenStorage.clear()
        onSessionExpired()
        return Promise.reject(refreshError)
      } finally {
        refreshPromise = null
      }
    }
    return Promise.reject(error)
  },
)

// ---------------------------------------------------------------------------
// Chuẩn hóa thông báo lỗi DRF ({detail}, {field: [msg]}, non_field_errors...)
// ---------------------------------------------------------------------------
export function getErrorMessage(error, fallback = 'Đã có lỗi xảy ra, vui lòng thử lại.') {
  if (!error) return fallback
  if (error.message === 'NO_REFRESH_TOKEN') return 'Phiên đăng nhập đã hết hạn.'
  const data = error.response?.data
  if (!error.response) {
    return 'Không kết nối được tới Backend. Kiểm tra server Django đang chạy ở cổng 8000.'
  }
  if (error.response.status === 429) {
    return 'Bạn thao tác quá nhanh (giới hạn tốc độ). Vui lòng đợi một chút rồi thử lại.'
  }
  if (typeof data === 'string') return data.slice(0, 300) || fallback
  if (data?.detail) return String(data.detail)
  if (data && typeof data === 'object') {
    const parts = Object.entries(data).map(([field, msgs]) => {
      const text = Array.isArray(msgs) ? msgs.join(' ') : String(msgs)
      return field === 'non_field_errors' ? text : `${field}: ${text}`
    })
    if (parts.length) return parts.join(' · ')
  }
  return fallback
}

/** Trả về lỗi theo từng trường để hiển thị ngay dưới input của form. */
export function getFieldErrors(error) {
  const data = error?.response?.data
  if (!data || typeof data !== 'object' || data.detail) return {}
  return Object.fromEntries(
    Object.entries(data).map(([field, msgs]) => [field, Array.isArray(msgs) ? msgs.join(' ') : String(msgs)]),
  )
}

// ---------------------------------------------------------------------------
// Các nhóm API theo nghiệp vụ
// ---------------------------------------------------------------------------
export const authApi = {
  login: (username, password) =>
    api.post(API_PATHS.auth.login, { username, password }, { skipAuth: true }).then((r) => r.data),
  register: (payload) => api.post(API_PATHS.auth.register, payload, { skipAuth: true }).then((r) => r.data),
  logout: (refresh) => api.post(API_PATHS.auth.logout, { refresh }),
  getProfile: () => api.get(API_PATHS.auth.profile).then((r) => r.data),
  updateProfile: (payload) => api.patch(API_PATHS.auth.profile, payload).then((r) => r.data),
}

export const reportsApi = {
  list: (page = 1) => api.get(API_PATHS.reports.list, { params: { page } }).then((r) => r.data),
  get: (id) => api.get(API_PATHS.reports.detail(id)).then((r) => r.data),
  create: (payload) => api.post(API_PATHS.reports.list, payload).then((r) => r.data),
  update: (id, payload) => api.patch(API_PATHS.reports.detail(id), payload).then((r) => r.data),
  remove: (id) => api.delete(API_PATHS.reports.detail(id)),

  /** Trả về `{ httpStatus, data, pollIntervalMs }`: 202 = đã vào hàng đợi, 201 = chạy đồng bộ xong. */
  createResearch: async (payload) => {
    const res = await api.post(API_PATHS.reports.research, payload, { timeout: 130000 })
    return {
      httpStatus: res.status,
      data: res.data,
      pollIntervalMs: Number(res.headers['x-poll-interval-ms']) || 1000,
    }
  },
  removeResearch: (id) => api.delete(API_PATHS.reports.researchDetail(id)),
  getItemStatus: (id) => api.get(API_PATHS.reports.itemStatus(id)).then((r) => r.data),
  getItemSeries: (id, params = {}) =>
    api.get(API_PATHS.reports.itemSeries(id), { params }).then((r) => r.data),
  listTopics: (params = {}) => api.get(API_PATHS.reports.topics, { params }).then((r) => r.data),
  // Lần gọi đầu sau khi Gold nạp lại mất vài giây (STL cho mọi chủ đề), sau đó Backend trả từ bộ đệm.
  topicTrends: (params = {}) =>
    api.get(API_PATHS.reports.topicTrends, { params, timeout: 60000 }).then((r) => r.data),
  modelComparison: () => api.get(API_PATHS.reports.models).then((r) => r.data),
}

export const advisorApi = {
  analyzeChannel: (payload) =>
    api.post(API_PATHS.advisor.analyzeChannel, payload, { timeout: 60000 }).then((r) => r.data),
  nicheRecommend: (payload) => api.post(API_PATHS.advisor.nicheRecommend, payload).then((r) => r.data),
  listHistory: (page = 1) => api.get(API_PATHS.advisor.history, { params: { page } }).then((r) => r.data),
  getHistory: (id) => api.get(API_PATHS.advisor.historyDetail(id)).then((r) => r.data),
  removeHistory: (id) => api.delete(API_PATHS.advisor.historyDetail(id)),
}

export const systemApi = {
  // /health/ trả 503 kèm payload khi DEGRADED: vẫn đọc body thay vì coi là lỗi.
  health: () =>
    api
      .get(API_PATHS.health, { skipAuth: true, timeout: 8000, validateStatus: (s) => s === 200 || s === 503 })
      .then((r) => r.data),
}

export default api
