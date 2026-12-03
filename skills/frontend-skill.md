# frontend-skill.md — frontend

> Agent skill for `frontend/` (customer portal `/app/*` and admin console `/admin/*`).

## Purpose
Single React SPA serving customers (quotes, purchase, payments, claims, documents, AI assistant, search) and staff
(approvals, rulesets, users, documents, analytics, notifications).

| Item | Value |
|------|-------|
| Language | TypeScript 5 (strict) |
| Framework | React 19, Vite 6, Material UI 6 (Grid2), Redux Toolkit + RTK Query, React Router 7 |
| Auth | MSAL (`@azure/msal-browser` 4, `@azure/msal-react` 3) → `/v1/auth/entra/exchange`; local password login for dev |
| Tests | Jest 29 + Testing Library (unit), Cypress 14 (E2E) |

## Folder structure
```
frontend/
├── src/
│   ├── app/            # store, api (RTK Query), theme (light/dark), colorMode, providers
│   ├── auth/           # msal.ts (VITE_AUTH_MODE=local|msal), guards
│   ├── features/       # customer/* (Landing, Products, Compare, Pages, Notifications, Assistant), admin/* (Admin, AdminPlus)
│   ├── components/     # Layout, charts (BarChart, DonutChart, ColumnSeries), shared widgets
│   ├── __tests__/      # Jest + Testing Library
│   └── main.tsx        # routes
├── cypress/e2e/        # 01-customer-journey, 02-assistant-and-search, 03-back-office
├── Dockerfile          # nginx-unprivileged :8080, VITE_* build args
└── nginx.conf          # CSP incl. login.microsoftonline.com
```

## Coding standards
* `strict` TS, no `any`; ESLint (typescript-eslint, react-hooks, jsx-a11y) and Prettier clean.
* Access token kept **in memory** only; refresh via HttpOnly cookie; no tokens in localStorage.
* Role-based route guards mirror server RBAC (server remains the authority).
* Money rendered from decimal strings with `Intl.NumberFormat`; never parse to float for arithmetic.
* Assistant chat renders citations as links to `/v1/documents/{id}/download?version=n`; never `dangerouslySetInnerHTML` (markdown via sanitizing renderer).
* WCAG 2.2 AA: labelled inputs, focus management, colour contrast via MUI theme tokens.

## Testing standards
Jest + Testing Library (`npm test`), Cypress E2E for AC flows (`npm run e2e` against compose on :3000).

## Commands
| Purpose | Command |
|---------|---------|
| Install | `cd frontend && npm ci` |
| **Lint Command** | `npm run typecheck` (tsc strict for app + Cypress) |
| Test | `npm test -- --coverage` and `npm run e2e` |
| **Build** | `npm run build` |
| **Run** | `npm run dev` (http://localhost:5173, proxies `/v1` to gateway :8000) or compose → http://localhost:3000 |
| **Docker** | `docker build --build-arg VITE_AUTH_MODE=msal -t ${ACR}/insurasafe/frontend:${GIT_SHA} frontend` |
| **Deploy** | `helm upgrade --install frontend kubernetes/helm/insurasafe-frontend -n insurasafe --set image.tag=${GIT_SHA} --atomic` |

## Definition of Done
Feature matches AC IDs; generated clients up to date; lint/type/test/e2e/axe green; no console errors; CSP not weakened; screenshots in PR; 2 approvals.
