import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'VITE_')
  const backend = env.VITE_BACKEND_PROXY_URL || 'http://127.0.0.1:8000'
  return {
    plugins: [react()],
    server: { proxy: { '/auth': backend, '/ws': { target: backend, ws: true } } },
  }
})
