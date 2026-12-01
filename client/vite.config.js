import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  server: {
      port: 3000,
      host: true,
  },
  build: {
      // Output goes to ./dist, which docker-compose mounts from backend/dist so the
      // Django backend can serve it (see backend/frontend and WHITENOISE_ROOT).
      outDir: 'dist',
      emptyOutDir: true,
  },
  plugins: [react()],
});
