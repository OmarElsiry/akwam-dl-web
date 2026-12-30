import { defineConfig } from "cf/config";

export default defineConfig({
  worker: {
    name: "lazyus",
    compatibilityDate: "2026-03-01",
    entrypoint: "./src/index.mjs",
    observability: { enabled: false },
  },
});
