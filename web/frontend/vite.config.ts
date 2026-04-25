import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig(({ command }) => ({
  base: command === 'build' ? '/__frontend/' : '/',
  plugins: [vue()],
  build: {
    manifest: true,
    rollupOptions: {
      output: {
        manualChunks(id) {
          const normalized = id.replaceAll('\\', '/')

          if (
            /node_modules\/.*echarts/.test(normalized)
            || normalized.includes('/src/lib/echarts.ts')
          ) {
            return 'vendor-echarts'
          }
          if (
            normalized.includes('node_modules/vue')
            || normalized.includes('node_modules/@vue')
          ) {
            return 'vendor-vue'
          }
          return undefined
        },
      },
    },
  },
  server: {
    host: '127.0.0.1',
    port: 5173,
    proxy: {
      '/api': {
        target: process.env.VITE_DEV_PROXY_TARGET || 'http://127.0.0.1:5000',
        changeOrigin: true,
      },
    },
  },
}))
