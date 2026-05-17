import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

function hmrConfig(env: Record<string, string>) {
  if (env.VITE_HMR_DISABLED === 'true') return false
  const host = env.VITE_HMR_HOST?.trim()
  const clientPort = env.VITE_HMR_CLIENT_PORT?.trim()
  const protocol = env.VITE_HMR_PROTOCOL?.trim() as 'ws' | 'wss' | undefined
  if (!host && !clientPort && !protocol) {
    // Behind nginx on :80 — browser must not use Vite's internal :3000 for HMR.
    return { clientPort: 80, protocol: 'ws' as const }
  }
  return {
    ...(host ? { host } : {}),
    ...(clientPort ? { clientPort: Number(clientPort) } : {}),
    ...(protocol ? { protocol } : {}),
  }
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '.', '')
  const apiTarget = env.VITE_DEV_API_TARGET || 'http://localhost:8000'
  const wsTarget = env.VITE_DEV_WS_TARGET || 'ws://localhost:8000'

  return {
    plugins: [react()],
    server: {
      allowedHosts: ['pulse.trazor.cloud', 'localhost'],
      host: true,
      port: 3000,
      hmr: hmrConfig(env),
      watch: {
        usePolling: true,
      },
      proxy: {
        '/api': {
          target: apiTarget,
          changeOrigin: true,
        },
        '/ws': {
          target: wsTarget,
          ws: true,
          changeOrigin: true,
        },
      },
    },
    build: {
      outDir: 'dist',
      sourcemap: false,
    },
  }
})
