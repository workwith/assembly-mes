import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vite'

export default defineConfig({
  base: '/mobile/',
  plugins: [vue()],
  server: { port: 5174, proxy: { '/api': 'http://127.0.0.1:8080' } },
})
