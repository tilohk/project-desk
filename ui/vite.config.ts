import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

const api = 'http://127.0.0.1:8765'

export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    // During development the UI runs on :5173 and forwards API calls to the local backend.
    proxy: { '/api': api, '/health': api },
  },
  build: {
    // The backend serves the built UI from its package, so there is one origin in production.
    outDir: '../src/project_desk/web',
    emptyOutDir: true,
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test-setup.ts'],
  },
})
