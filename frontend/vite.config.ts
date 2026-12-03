import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// 프론트 개발 서버 설정 파일. /api 요청을 FastAPI 서버로 전달

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // 터널 주소(trycloudflare.com)로 들어오는 접속 허용
    allowedHosts: ['.trycloudflare.com'],
    proxy: {
      // /api로 시작하는 요청을 8000번 포트의 FastAPI 서버로 전달
      '/api': 'http://127.0.0.1:8000',
    },
  },
})