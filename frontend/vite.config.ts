import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In development the API runs on :8101 (uvicorn app.main:app --port 8101).
export default defineConfig({
  plugins: [react()],
  server: { port: 5175, proxy: { "/api": "http://127.0.0.1:8101", "/auth": "http://127.0.0.1:8101" } },
});
