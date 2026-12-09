import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

const api = process.env.SPORTATLAS_API ?? 'http://127.0.0.1:8080';

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: { '/api': api } },
  build: { outDir: 'dist', sourcemap: false, chunkSizeWarningLimit: 1500 },
  test: { environment: 'jsdom', include: ['tests/unit/**/*.test.ts', 'tests/unit/**/*.test.tsx'] },
});
