import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Dev: the React app calls /api/*, proxied to FastAPI on :8000 (prefix stripped).
// Prod: `npm run build` writes dist/, which FastAPI serves at "/" with the API at root paths.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
        rewrite: (p) => p.replace(/^\/api/, ''),
      },
    },
  },
})
