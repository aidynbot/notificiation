import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";

export default defineConfig({
  root: fileURLToPath(new URL("./frontend", import.meta.url)),
  plugins: [react()],
  build: { outDir: fileURLToPath(new URL("./src/web/static", import.meta.url)), emptyOutDir: true },
  server: { proxy: { "/files": "http://127.0.0.1:8000", "/notifications": "http://127.0.0.1:8000", "/ocr": "http://127.0.0.1:8000" } },
});
