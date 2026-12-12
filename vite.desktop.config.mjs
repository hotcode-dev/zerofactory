import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));

export default defineConfig({
  plugins: [
    react({
      jsxRuntime: 'classic',
    }),
  ],
  build: {
    outDir: path.resolve(__dirname, 'desktop'),
    emptyOutDir: false,
    lib: {
      entry: path.resolve(__dirname, 'dashboard/src/desktop-entry.jsx'),
      formats: ['es'],
      fileName: () => 'plugin.js',
    },
    rollupOptions: {
      external: ['@hermes/plugin-sdk', 'react', 'react/jsx-runtime'],
    },
    minify: false,
  },
});
