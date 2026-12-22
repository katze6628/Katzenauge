import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  // The built interface ships inside the Python package, so users do not need Node.
  build: { outDir: "../backend/src/katzenauge/web", emptyOutDir: true, assetsInlineLimit: 0 },
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8420",
        changeOrigin: true,
        // The backend only accepts changes from its own address.
        headers: { origin: "http://127.0.0.1:8420" },
      },
    },
  },
  test: { environment: "jsdom" },
});
