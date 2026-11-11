import { defineConfig } from "vitest/config";
import vue from "@vitejs/plugin-vue";
export default defineConfig({
  plugins: [vue()],
  test: { include: ["tests/**/*.test.ts"], environment: "node" },
  build: { chunkSizeWarningLimit: 1200 },
  server: {
    host: "127.0.0.1", port: 5173, strictPort: true,
    proxy: { "/api/v1": { target: process.env.QINGJUAN_BACKEND_URL || "http://127.0.0.1:8000", changeOrigin: false } },
  },
});
