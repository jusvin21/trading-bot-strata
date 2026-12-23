// vite.config.js - how Vite builds the React app.
// `npm run dev`   -> live-reloading dev server on :5173 that forwards /api to FastAPI on :8000
// `npm run build` -> plain HTML/JS/CSS files in web/dist, which FastAPI serves (no Node needed)
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { proxy: { '/api': 'http://localhost:8000' } },
})
