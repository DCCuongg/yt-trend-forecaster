// Đường dẫn API khớp với backend/core/urls.py và urls.py của từng app.
export const API_PATHS = {
  health: '/api/v1/health/',
  auth: {
    register: '/api/v1/auth/register/',
    login: '/api/v1/auth/login/',
    logout: '/api/v1/auth/logout/',
    refresh: '/api/v1/auth/refresh/',
    profile: '/api/v1/auth/profile/',
  },
  reports: {
    list: '/api/v1/reports/list/',
    detail: (id) => `/api/v1/reports/list/${id}/`,
    research: '/api/v1/reports/research/',
    researchDetail: (id) => `/api/v1/reports/research/${id}/`,
    itemStatus: (id) => `/api/v1/reports/items/${id}/status/`,
    itemSeries: (id) => `/api/v1/reports/items/${id}/series/`,
    topics: '/api/v1/reports/topics/',
  },
  advisor: {
    analyzeChannel: '/api/v1/advisor/analyze-channel/',
    nicheRecommend: '/api/v1/advisor/niche-recommend/',
    history: '/api/v1/advisor/history/',
    historyDetail: (id) => `/api/v1/advisor/history/${id}/`,
  },
}

// Chỉ LGBM_14DAY có model thật trên Hugging Face; Backend trả 400 cho PROPHET_QUARTER / LSTM_YEAR.
// Ba model chạy độc lập để so sánh, không kết hợp kết quả. Luật kiểm tra khớp Backend:
// - recursive (LightGBM): dự báo từng ngày nối tiếp, đi qua được khoảng trống tối đa maxGapDays;
// - direct (N-BEATSx, TFT): dự báo 14 ngày một lần từ ngày sau dữ liệu cuối, không nối qua khoảng trống,
//   chỉ nhận chủ đề có >= minHistoryDays ngày lịch sử (phủ >= 90%) như lúc đánh giá trong notebook.
export const MODEL_TYPES = [
  {
    value: 'LGBM_14DAY',
    label: 'LightGBM 14 ngày',
    short: 'LightGBM',
    notebook: '02',
    kind: 'recursive',
    maxHorizon: 14,
    minHistoryDays: 30,
    maxGapDays: 60,
    available: true,
  },
  {
    value: 'NBEATSX_14DAY',
    label: 'N-BEATSx 14 ngày',
    short: 'N-BEATSx',
    notebook: '05',
    kind: 'direct',
    maxHorizon: 14,
    minHistoryDays: 140,
    maxGapDays: 0,
    available: true,
  },
  {
    value: 'TFT_14DAY',
    label: 'TFT 14 ngày',
    short: 'TFT',
    notebook: '06',
    kind: 'direct',
    maxHorizon: 14,
    minHistoryDays: 140,
    maxGapDays: 0,
    available: true,
  },
]

export const modelInfo = (value) => MODEL_TYPES.find((m) => m.value === value)

export const ITEM_STATUS = {
  PENDING: { label: 'Đang chờ', tone: 'neutral', icon: '…' },
  PROCESSING: { label: 'Đang chạy', tone: 'info', icon: '↻' },
  SUCCESS: { label: 'Thành công', tone: 'good', icon: '✓' },
  COMPLETED: { label: 'Thành công', tone: 'good', icon: '✓' },
  FAILED: { label: 'Thất bại', tone: 'critical', icon: '✕' },
}

export const REPORT_STATUS = {
  DRAFT: { label: 'Bản nháp', tone: 'neutral', icon: '✎' },
  READY: { label: 'Đã có kết quả', tone: 'good', icon: '✓' },
  ARCHIVED: { label: 'Lưu trữ', tone: 'neutral', icon: '▣' },
}

export const TREND_DIRECTION = {
  RISING: { label: 'Đang tăng', tone: 'good', icon: '▲' },
  STABLE: { label: 'Ổn định', tone: 'neutral', icon: '■' },
  COOLING: { label: 'Đang giảm', tone: 'serious', icon: '▼' },
}

export const USER_ROLES = [
  { value: 'CREATOR', label: 'Nhà sáng tạo nội dung' },
  { value: 'STUDENT', label: 'Sinh viên' },
]

// Màu biểu đồ đọc từ CSS custom properties (index.css) để tự đổi theo light/dark.
export const CHART_COLORS = {
  historical: 'var(--series-1)',
  forecast: 'var(--series-2)',
  band: 'var(--series-2)',
  grid: 'var(--grid)',
  axis: 'var(--axis)',
  textSecondary: 'var(--text-secondary)',
}

export const HISTORICAL_WINDOW_OPTIONS = [30, 60, 90]

export const STORAGE_KEYS = {
  access: 'ytf.access',
  refresh: 'ytf.refresh',
  theme: 'ytf.theme',
}
