import { defineConfig } from "cypress";

// End-to-end tests against a running stack (docker compose): npm run e2e   (CYPRESS_BASE_URL defaults to http://localhost:3000)
export default defineConfig({
  e2e: {
    baseUrl: process.env.CYPRESS_BASE_URL ?? "http://localhost:3000",
    specPattern: "cypress/e2e/**/*.cy.ts",
    supportFile: "cypress/support/e2e.ts",
    defaultCommandTimeout: 15000,
    video: false,
    retries: { runMode: 1, openMode: 0 },
    env: { password: "InsuraSafe@2026" },
  },
});
