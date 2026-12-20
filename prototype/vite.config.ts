import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import path from 'node:path'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    // Bind explicitly to IPv4 loopback. Vite's default `localhost` can bind IPv6-only (::1)
    // while WebView2 resolves localhost to 127.0.0.1, which leaves the desktop window blank.
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
  },
  resolve: {
    alias: {
      '@': path.resolve(import.meta.dirname, './src'),
    },
  },
  test: {
    coverage: {
      include: [
        'src/lib/api.ts',
        'src/lib/live.ts',
        'src/lib/router.tsx',
        'src/lib/desktop.ts',
      ],
      thresholds: {
        statements: 80,
        branches: 80,
        functions: 80,
        lines: 80,
      },
    },
  },
})
