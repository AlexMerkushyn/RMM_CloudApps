import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Dev overrides: API_TARGET=http://127.0.0.1:8010 PORT=3010 npm run dev
const apiTarget = process.env.API_TARGET || 'http://127.0.0.1:8000'

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    port: Number(process.env.PORT) || 3000,
    host: true,
    proxy: {
      '/api': {
        target: apiTarget,
        changeOrigin: true,
      },
      '/static': {
        target: apiTarget,
        changeOrigin: true,
      }
    }
  }
})
