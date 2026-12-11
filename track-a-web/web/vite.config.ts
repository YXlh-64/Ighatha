import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The built bundle is served by FastAPI from the same origin as /api/v1.
// In development, proxy API calls to the backend so the browser still talks to one origin.
export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/api': 'http://localhost:8000' } },
  build: { outDir: 'dist', assetsDir: 'assets', sourcemap: false },
})
