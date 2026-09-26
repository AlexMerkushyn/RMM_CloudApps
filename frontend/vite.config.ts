import { defineConfig, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'
import fs from 'node:fs'
import path from 'node:path'

// Dev overrides: API_TARGET=http://127.0.0.1:8010 PORT=3010 npm run dev
const apiTarget = process.env.API_TARGET || 'http://127.0.0.1:8000'

// Self-hosted draw.io (scripts/install_drawio.sh → vendor/drawio). In production nginx serves
// /drawio/ from that directory; in dev this middleware does. It is never copied into dist.
const DRAWIO_DIR = path.resolve(__dirname, '../vendor/drawio')
const MIME: Record<string, string> = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8',
  '.json': 'application/json', '.svg': 'image/svg+xml', '.png': 'image/png', '.gif': 'image/gif',
  '.jpg': 'image/jpeg', '.ico': 'image/x-icon', '.xml': 'application/xml', '.txt': 'text/plain; charset=utf-8',
  '.woff': 'font/woff', '.woff2': 'font/woff2', '.ttf': 'font/ttf', '.map': 'application/json',
}
const drawioDev = (): Plugin => ({
  name: 'drawio-dev',
  configureServer(server) {
    server.middlewares.use('/drawio', (req, res, next) => {
      const rel = decodeURIComponent((req.url || '/').split('?')[0])
      const file = path.join(DRAWIO_DIR, rel.endsWith('/') ? `${rel}index.html` : rel)
      if (!file.startsWith(DRAWIO_DIR) || !fs.existsSync(file) || !fs.statSync(file).isFile()) return next()
      res.setHeader('Content-Type', MIME[path.extname(file).toLowerCase()] || 'application/octet-stream')
      // The editor runs in a sandboxed iframe (opaque origin), so it loads its own files cross-origin
      res.setHeader('Access-Control-Allow-Origin', '*')
      fs.createReadStream(file).pipe(res)
    })
  },
})

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react(), drawioDev()],
  server: {
    port: Number(process.env.PORT) || 3000,
    host: true,
    proxy: {
      '/api': {
        target: apiTarget,
        changeOrigin: true,
      },
      '/static': {
        target: apiTarget,
        changeOrigin: true,
      }
    }
  }
})
