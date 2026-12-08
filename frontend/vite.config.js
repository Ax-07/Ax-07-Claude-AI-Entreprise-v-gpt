import { defineConfig } from 'vite';
import { fileURLToPath } from 'node:url';

// Le build ne peut vider que le répertoire réservé à l'aperçu.
export default defineConfig({
  base: '/react-preview/',
  build: {
    outDir: fileURLToPath(new URL('../ai_studio/web/react-preview/', import.meta.url)),
    emptyOutDir: true,
    assetsInlineLimit: 0,
    sourcemap: false,
  },
});
