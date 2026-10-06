import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const runtimeTarget = "http://127.0.0.1:8000";
const proxy = {
  target: runtimeTarget,
  changeOrigin: false,
};

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/health": proxy,
      "/tasks": proxy,
      "/leases": proxy,
      "/events": proxy,
    },
  },
  preview: {
    proxy: {
      "/health": proxy,
      "/tasks": proxy,
      "/leases": proxy,
      "/events": proxy,
    },
  },
});
