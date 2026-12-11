// Vite config (FE-1). `npm run dev` -> http://localhost:5173, and /api is proxied to the FastAPI backend on :8000.
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/api": "http://localhost:8000" },
  },
});
