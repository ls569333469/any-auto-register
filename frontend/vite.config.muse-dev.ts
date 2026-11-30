import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import path from 'path'

// Local helper: proxy /api to the Muse simulation instance on 8010.
// Does not change the default vite.config.ts (still 8000) and does not write static/.
export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': 'http://127.0.0.1:8010',
    },
  },
})
