import { readFile } from 'node:fs/promises';
import { defineConfig, loadEnv, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
import path from 'path';

function sirensFeatureScripts(): Plugin {
  // These scripts share browser globals and must run before the React entry.
  const sources = [
    'app-core', 'enhancements', 'workflow', 'information', 'reference-data',
    'evidence', 'statistics-data', 'statistics-downloads', 'statistics',
    'content-home', 'activity-shader', 'figma-content', 'report-downloads',
    'vendor/lenis/lenis.min', 'source-texts', 'source-catalog', 'report-view',
    'news-view', 'mail-views', 'profile-view', 'workspace', 'workspace-actions',
  ];

  return {
    name: 'sirens-feature-scripts',
    async transformIndexHtml() {
      const scripts = await Promise.all(sources.map((source) =>
        readFile(path.resolve(__dirname, 'src/features', `${source}.js`), 'utf8'),
      ));

      return ['window.sirensAssetBase="";', ...scripts].map((script) => ({
        tag: 'script',
        children: script.replace(/<\/script/gi, '<\\/script'),
        injectTo: 'body' as const,
      }));
    },
  };
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '');

  return {
    plugins: [react(), tailwindcss(), sirensFeatureScripts()],
    resolve: {
      alias: {
        '@': path.resolve(__dirname, './src'),
      },
    },
    server: {
      port: Number(env.VITE_PORT) || 5173,
      proxy: {
        '/api': {
          target: env.VITE_BACKEND_TARGET || 'http://localhost:8080',
          changeOrigin: true,
        },
        '/ai': {
          target: env.VITE_AI_TARGET || 'http://localhost:8000',
          changeOrigin: true,
        },
      },
    },
  };
});

