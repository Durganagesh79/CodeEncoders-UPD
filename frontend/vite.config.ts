import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

const apiProxyTarget = 'http://127.0.0.1:8000';
const sharedProxy = {
  '/api': {
    target: apiProxyTarget,
    changeOrigin: false,
    xfwd: true,
  },
  '/docs': {
    target: apiProxyTarget,
    changeOrigin: false,
    xfwd: true,
  },
  '/redoc': {
    target: apiProxyTarget,
    changeOrigin: false,
    xfwd: true,
  },
  '/openapi.json': {
    target: apiProxyTarget,
    changeOrigin: false,
    xfwd: true,
  },
};

export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    proxy: sharedProxy,
  },
  preview: {
    host: '127.0.0.1',
    port: 5173,
    proxy: sharedProxy,
  },
  test: {
    globals: true,
    environment: 'jsdom',
    setupFiles: './src/test/setup.ts',
    css: true,
  },
});

