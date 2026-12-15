import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";

const at = (p: string) => fileURLToPath(new URL(p, import.meta.url));

// In development the API runs on :8101 (uvicorn app.main:app --port 8101).
export default defineConfig({
  plugins: [react()],
  // The Aadi UI kit is vendored (pinned and checksummed) in src/aadi-ui; see src/aadi-ui/UI_KIT_MANIFEST.json.
  resolve: { alias: { "@aadi/design-tokens": at("./src/aadi-ui/design-tokens/index.ts"), "@aadi/theme-engine": at("./src/aadi-ui/theme-engine/index.ts"), "@aadi/web-ui": at("./src/aadi-ui/web-ui/index.ts") } },
  server: { port: 5175, proxy: { "/api": "http://127.0.0.1:8101", "/auth": "http://127.0.0.1:8101" } },
});
