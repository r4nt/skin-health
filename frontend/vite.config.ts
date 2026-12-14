import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

function parseAllowedHosts(raw: string | undefined): string[] | true {
  if (!raw || !raw.trim()) {
    return ["localhost", "127.0.0.1"];
  }
  const trimmed = raw.trim();
  if (trimmed === "*") {
    return true;
  }
  return [
    "localhost",
    "127.0.0.1",
    ...trimmed
      .split(",")
      .map((item) => item.trim())
      .filter(Boolean),
  ];
}

export default defineConfig({
  plugins: [react()],
  server: {
    host: "0.0.0.0",
    port: 5173,
    allowedHosts: parseAllowedHosts(process.env.DEV_ALLOWED_HOSTS),
    proxy: {
      "/api": {
        target: process.env.VITE_API_PROXY_TARGET || "http://127.0.0.1:8000",
        changeOrigin: false,
      },
    },
  },
});
