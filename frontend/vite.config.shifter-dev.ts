import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import path from 'path'

// Local helper: proxy /api to the isolated Shifter/dev backend on 8011.
// Does not change default vite.config.ts (still 8000) or muse-dev (5173/8010),
// and does not write static/.
export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  server: {
    host: '127.0.0.1',
    port: 5174,
    strictPort: true,
    proxy: {
      '/api': 'http://127.0.0.1:8011',
    },
  },
})
