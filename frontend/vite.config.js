import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')

  return {
    plugins: [react()],
    server: {
      port: 5173,
      strictPort: true,
      // /api 요청은 FastAPI(Uvicorn, 8080)로 넘긴다
      proxy: {
        '/api': {
          target: env.VITE_API_PROXY_TARGET || 'http://localhost:8080',
          changeOrigin: true,
        },
      },
    },
    // 화면 테스트 (npm test). jsdom 에서 그린다
    test: {
      environment: 'jsdom',
      setupFiles: './src/test/setup.js',
    },
  }
})
