import { defineConfig } from 'wxt';
import tailwindcss from '@tailwindcss/vite';
import pkg from './package.json';

export default defineConfig({
  srcDir: 'src',
  // The unpacked build goes straight into dist/ (dist/manifest.json at its root).
  // dist/ is committed so users can load it without Node. `wxt dev` writes there too,
  // so run `pnpm build` before committing.
  outDir: 'dist',
  outDirTemplate: '',
  modules: ['@wxt-dev/module-react'],
  vite: () => ({
    plugins: [tailwindcss()],
  }),
  manifest: {
    name: 'PURA',
    description:
      'Fills job applications from your career-kit tracker. Fork of Mira by Hyunwoo Kim (MIT).',
    version_name: `${pkg.version}-kit`,
    permissions: [
      'activeTab',
      'tabs',
      'sidePanel',
      'storage',
      'offscreen',
      'unlimitedStorage',
      'scripting',
      'webNavigation',
      'contextMenus',
      'alarms',
    ],
    commands: {
      _execute_action: {
        suggested_key: { default: 'Ctrl+Shift+E', mac: 'Command+Shift+E' },
        description: 'Open PURA side panel',
      },
      'trigger-fill': {
        suggested_key: { default: 'Ctrl+Shift+F', mac: 'Command+Shift+F' },
        description: 'Auto-fill with active profile',
      },
    },
    action: {
      default_title: 'PURA',
    },
    icons: {
      16: 'icon-16.png',
      32: 'icon-32.png',
      48: 'icon-48.png',
      96: 'icon-96.png',
      128: 'icon-128.png',
    },
    // <all_urls>: upstream on-demand injection into ATS pages. 127.0.0.1:5057: the local
    // career tracker, called from the background service worker only.
    host_permissions: ['<all_urls>', 'http://127.0.0.1:5057/*'],
    // wasm-unsafe-eval is required for ONNX Runtime (ort-wasm-simd-threaded)
    // which powers the on-device ML model for form field classification.
    // No remote code is loaded — all WASM binaries are bundled with the extension.
    // Fork: every fetch-class directive is locked, so extension pages and the service
    // worker reach only their own files and the local tracker.
    // 'unsafe-inline' in style-src: Radix and React inject <style> elements at run time. It
    // allows styles only, never scripts, and script-src stays 'self' plus wasm-unsafe-eval.
    content_security_policy: {
      extension_pages:
        [
          "default-src 'self'",
          "script-src 'self' 'wasm-unsafe-eval'",
          "object-src 'none'",
          "connect-src 'self' http://127.0.0.1:5057",
          "img-src 'self'",
          "font-src 'self'",
          "style-src 'self' 'unsafe-inline'",
          "worker-src 'self'",
          "frame-src 'none'",
          "child-src 'none'",
          "form-action 'none'",
          "base-uri 'none'",
        ].join('; ') + ';',
    },
    web_accessible_resources: [
      {
        resources: ['models/unified/*', 'models/unified/onnx/*', 'assets/*.ttf'],
        matches: ['<all_urls>'],
      },
    ],
  },
});
