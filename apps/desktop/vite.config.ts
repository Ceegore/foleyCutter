import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';
import { dirname, resolve } from 'node:path';
import { defineConfig, type Plugin } from 'vite';
import react, { type BabelOptions } from '@vitejs/plugin-react';

const here = dirname(fileURLToPath(import.meta.url));
const repoRoot = resolve(here, '..', '..');
const root = resolve(here, 'renderer');
const outDir = resolve(here, 'dist');
const entry = resolve(root, 'index.html');
const require = createRequire(import.meta.url);
const rendererIstanbul = process.env.FOLEY_RENDERER_ISTANBUL === '1';
const babelPlugins: NonNullable<BabelOptions['plugins']> = [];
if (rendererIstanbul) {
  const istanbulPlugin = require(resolve(
    repoRoot, '.local', 'qa', 'node-lib', 'node_modules', 'babel-plugin-istanbul',
  ));
  babelPlugins.push([istanbulPlugin, {
    cwd: repoRoot,
    exclude: ['**/node_modules/**'],
    compact: true,
    produceSourceMap: true,
    coverageGlobalScope: 'globalThis',
    coverageGlobalScopeFunc: false,
  }]);
}

/**
 * Strikte Produktions-CSP für das Renderer-Bundle. Medien laufen ausschließlich
 * über den in der Main registrierten `foley:`-Handler; `connect-src` erlaubt nur
 * denselben Ursprung und `foley:` (Loop-Puffer), damit keine Telemetrie oder
 * Remote-RPC möglich ist. `dev:build` (nicht dev:serve) bleibt bewusst eng.
 */
const CSP_POLICY = [
  "default-src 'none'",
  "script-src 'self'",
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data:",
  "font-src 'self'",
  "media-src 'self' app: foley:",
  "connect-src 'self' foley:",
  "worker-src 'self' blob:",
  "form-action 'none'",
  "base-uri 'none'",
].join('; ');

function cspPlugin(): Plugin {
  return {
    name: 'foley-strict-csp',
    apply: 'build',
    transformIndexHtml(html) {
      return html.replace(
        /<meta\s+http-equiv="Content-Security-Policy"[^>]*>\s*/i,
        '',
      ).replace(
        /<head>/i,
        `<head>\n    <meta http-equiv="Content-Security-Policy" content="${CSP_POLICY}" />`,
      );
    },
  };
}

export default defineConfig({
  root,
  base: './',
  plugins: [
    react(rendererIstanbul ? {babel: {plugins: babelPlugins}} : undefined),
    cspPlugin(),
  ],
  build: {
    outDir,
    emptyOutDir: true,
    target: 'chrome120',
    sourcemap: false,
    rollupOptions: {
      input: entry,
      output: {
        entryFileNames: 'assets/[name]-[hash].js',
        chunkFileNames: 'assets/[name]-[hash].js',
        assetFileNames: 'assets/[name]-[hash][extname]',
      },
    },
  },
  server: {
    strictPort: true,
    host: '127.0.0.1',
  },
});
