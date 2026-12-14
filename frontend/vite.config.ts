import { defineConfig, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';

/**
 * DEV SERVER ONLY: allow inline styles, which is how Vite delivers CSS.
 *
 * `index.html` carries a strict CSP (`style-src 'self'`). A production build
 * emits CSS as a separate `.css` file, which `'self'` permits. The dev server
 * instead injects every imported stylesheet as an inline `<style>` tag, which
 * that policy refuses - measured: 0 stylesheets applied and the body falling
 * back to Times New Roman on :5173, while the built copy on :8099 was styled.
 *
 * `apply: 'serve'` means this plugin never runs during `vite build`, so the
 * shipped `index.html` keeps the strict policy byte-for-byte. Only
 * `style-src` is relaxed; `script-src` stays `'self'`.
 */
function devInlineStyles(): Plugin {
  return {
    name: 'dev-inline-styles-csp',
    apply: 'serve',
    transformIndexHtml(html) {
      return html.replace("style-src 'self'", "style-src 'self' 'unsafe-inline'");
    },
  };
}

/**
 * The API is served from the SAME ORIGIN in production: FastAPI mounts the
 * built assets and serves `/api/v1` itself, so the session cookie travels
 * with `credentials: 'same-origin'` and there is no CORS configuration to
 * get wrong. The dev proxy below reproduces that single origin during
 * development - without it, the browser would treat the Vite server and the
 * API as different origins and drop the session cookie.
 */
export default defineConfig({
  plugins: [react(), devInlineStyles()],
  // Assets are served under /app by the backend, so every emitted URL must be
  // relative to that prefix rather than to the domain root.
  base: '/app/',
  build: {
    // Built into the directory FastAPI already mounts. Relative to this
    // config's own folder, so it is `frontend/dist` - the source and its
    // build output live under ONE `frontend/`, not two sibling folders.
    outDir: 'dist',
    emptyOutDir: true,
    // NO source maps in the shipped build. With `true`, the backend served
    // `/app/assets/index-*.js.map` (1.6 MB, measured 2026-12-09) to anyone,
    // signed in or not: the full source, including every comment explaining
    // how the security controls work. `'hidden'` would still emit the file
    // into `dist/`, which FastAPI serves, so it is not enough.
    sourcemap: false,
  },
  server: {
    port: 5173,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8099', changeOrigin: false },
      '/health': { target: 'http://127.0.0.1:8099', changeOrigin: false },
    },
  },
});
