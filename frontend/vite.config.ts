import { defineConfig } from "vite";
import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";

// In dev, the Vite dev server proxies API calls to the FastAPI backend (localhost:8000).
// In production the same-origin FastAPI app serves both the SPA and the API.
export default defineConfig({
  root: fileURLToPath(new URL("./", import.meta.url)),
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      context: (path) =>
        /^\/(score|chase-list|builds|what-if|seed|health)\b/.test(path),
      target: "http://localhost:8000",
    },
  },
  build: {
    outDir: "dist",
    sourcemap: true,
  },
});