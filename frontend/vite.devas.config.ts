// Local review only: signs the dev server in as a seeded Aadi-Test person (DEV_AS=prajakta, namrata, ...) by adding dev headers to the API calls. Never used in production builds.
import { defineConfig, mergeConfig } from "vite";
import base from "./vite.config";
const who = process.env.DEV_AS ?? "prajakta";
// The API only accepts state-changing requests from its own address (APP_BASE_URL, http://localhost:5175 in development), so the proxy says the request came from there.
const headers = { origin: "http://localhost:5175", "x-dev-user": `dev-${who}`, "x-dev-email": `${who}@aadi-test.example.com`, "x-dev-name": who[0].toUpperCase() + who.slice(1) };
export default mergeConfig(base, defineConfig({ server: { port: Number(process.env.DEV_PORT ?? 5176), proxy: { "/api": { target: "http://127.0.0.1:8101", headers }, "/auth": "http://127.0.0.1:8101" } } }));
