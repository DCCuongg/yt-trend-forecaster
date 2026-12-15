import process from 'node:process'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

// https://vite.dev/config/
// Ở chế độ dev, mọi request `/api/*` được proxy sang Django (mặc định http://localhost:8000)
// nên trình duyệt không gặp lỗi CORS. Đổi đích bằng biến VITE_PROXY_TARGET trong `.env.local`.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const proxyTarget = env.VITE_PROXY_TARGET || 'http://localhost:8000'

  return {
    plugins: [react()],
    server: {
      port: 5173,
      proxy: {
        '/api': { target: proxyTarget, changeOrigin: true },
      },
    },
  }
})
