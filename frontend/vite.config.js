import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// base './' so the built site works from any folder and from Amplify manual deploys.
export default defineConfig({
  base: './',
  plugins: [react()],
  define: { global: 'globalThis' }, // needed by amazon-cognito-identity-js
  server: { proxy: { '/api': 'http://localhost:8000', '/config.js': 'http://localhost:8000' } },
});
