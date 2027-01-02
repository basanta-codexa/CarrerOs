import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// The backend API runs on port 8000; proxying avoids CORS in development
// and lets a production build be served from the same origin.
const apiProxy = {
  '/api': 'http://127.0.0.1:8000',
  '/health': 'http://127.0.0.1:8000',
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  // Keep one .env at the repo root for both backend and VITE_* frontend settings.
  envDir: '..',
  server: { port: 5173, proxy: apiProxy },
  preview: { port: 5173, proxy: apiProxy },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
  },
})
