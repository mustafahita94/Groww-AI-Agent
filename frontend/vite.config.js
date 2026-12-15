import { defineConfig, loadEnv } from 'vite'
import { resolve } from 'node:path'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const apiTarget = (env.VITE_API_BASE_URL || 'http://127.0.0.1:8000').replace(/\/$/, '')
  const runApiKey = env.RUN_API_KEY || ''

  return {
    root: '.',
    envPrefix: ['VITE_'],
    server: {
      port: 5173,
      open: '/index.html',
      proxy: {
        '/api/runs': {
          target: apiTarget,
          changeOrigin: true,
          timeout: 120_000,
          proxyTimeout: 120_000,
          // Preserve /api/runs, /api/runs?limit=, and /api/runs/:id
          rewrite: (path) => path.replace(/^\/api\/runs/, '/runs'),
          configure: (proxy) => {
            proxy.on('proxyReq', (proxyReq) => {
              if (runApiKey) {
                proxyReq.setHeader('X-API-KEY', runApiKey)
              }
            })
          },
        },
        '/api/email': {
          target: apiTarget,
          changeOrigin: true,
          timeout: 120_000,
          proxyTimeout: 120_000,
          rewrite: () => '/deliver/email',
          configure: (proxy) => {
            proxy.on('proxyReq', (proxyReq) => {
              if (runApiKey) {
                proxyReq.setHeader('X-API-KEY', runApiKey)
              }
            })
          },
        },
      },
    },
    build: {
      rollupOptions: {
        input: {
          main: resolve(__dirname, 'index.html'),
          weeklyPulse: resolve(__dirname, 'weekly-pulse.html'),
          themes: resolve(__dirname, 'themes.html'),
          quotes: resolve(__dirname, 'quotes.html'),
          actions: resolve(__dirname, 'actions.html'),
          history: resolve(__dirname, 'history.html'),
          newRun: resolve(__dirname, 'new-run.html'),
          settings: resolve(__dirname, 'settings.html'),
        },
      },
    },
  }
})
