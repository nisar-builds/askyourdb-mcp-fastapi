import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// The API runs on :8000 (`uv run askyourdb`). In dev, Vite forwards API calls
// there; in production FastAPI serves the built files itself.
const api = process.env.API_URL ?? 'http://localhost:8000'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: {
      '/ask': api,
      '/history': api,
      '/health': api,
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    css: false,
    // The first chart loads Recharts lazily, which is slow in jsdom when every file runs at once.
    testTimeout: 15000,
  },
})
