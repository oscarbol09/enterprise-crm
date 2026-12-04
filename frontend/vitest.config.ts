import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import path from "path";

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./vitest.setup.ts"],
    env: {
      NEXT_PUBLIC_FEATURE_AI_COPILOT: "true",
      NEXT_PUBLIC_API_URL: "http://localhost:3000/api/bff",
      INTERNAL_API_URL: "http://localhost:8000/api/v1",
    },
    include: ["src/**/*.{test,spec}.{ts,tsx}"],
    coverage: {
      provider: "v8",
      reporter: ["text", "lcov"],
      include: [
        "src/lib/api-client.ts",
        "src/lib/api/**/*.ts",
        "src/lib/schemas/**/*.ts",
        "src/lib/query/**/*.ts",
        "src/lib/server/**/*.ts",
        "src/components/features/**/*.{ts,tsx}",
        "src/components/ui/**/*.{ts,tsx}",
      ],
    },
  },
});
