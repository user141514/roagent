import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const runtimeTarget = "http://127.0.0.1:8000";
const proxy = {
  target: runtimeTarget,
  changeOrigin: false,
};

const runtimeProxy = {
  "/health": proxy,
  "/integrations/orca": proxy,
  "/integrations/local-git": proxy,
  "/worktrees": proxy,
  "/studio": proxy,
  "/agents": proxy,
  "/artifacts": proxy,
  "/goals": proxy,
  "/tasks": proxy,
  "/leases": proxy,
  "/topics": proxy,
  "/subscriptions": proxy,
  "/topic-deliveries": proxy,
  "/events": proxy,
};

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: runtimeProxy,
  },
  preview: {
    proxy: runtimeProxy,
  },
});
