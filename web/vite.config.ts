import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  build: { license: { fileName: "third-party-licenses.md" }, chunkSizeWarningLimit: 1200 },
  server: { proxy: { "/api": { target: "http://localhost:8080", changeOrigin: false } } },
});
