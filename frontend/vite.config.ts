import { fileURLToPath } from 'node:url'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  build: {
    rollupOptions: {
      // Two pages: the reader itself, and the standalone full-translation
      // window it opens in a new tab.
      input: {
        index: fileURLToPath(new URL('./index.html', import.meta.url)),
        translate: fileURLToPath(new URL('./translate.html', import.meta.url)),
      },
    },
  },
})
