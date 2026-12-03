/** Jest unit/component tests (React Testing Library). Cypress covers end-to-end flows. */
module.exports = {
  testEnvironment: "jsdom",
  roots: ["<rootDir>/src"],
  testMatch: ["**/__tests__/**/*.test.ts?(x)"],
  transform: { "^.+\\.tsx?$": ["ts-jest", { tsconfig: "tsconfig.jest.json" }] },
  setupFilesAfterEnv: ["<rootDir>/src/__tests__/setup.ts"],
  moduleNameMapper: { "\\.(css|svg|png)$": "identity-obj-proxy", "^(.*)/auth/msal$": "<rootDir>/src/__tests__/msalMock.ts" },
  collectCoverageFrom: ["src/**/*.{ts,tsx}", "!src/main.tsx", "!src/**/*.d.ts"],
  coverageThreshold: { global: { lines: 20 } },
};
