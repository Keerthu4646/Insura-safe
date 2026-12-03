# Git commands & GitHub push instructions

## 1. Initialise the repository (first time)
```bash
cd insura-safe
git init -b main
git config core.autocrlf input          # Windows: git config core.autocrlf true
git add .
git status                              # confirm infrastructure/.env is NOT listed (it is in .gitignore)
git commit -m "feat: insura-safe platform — 15 microservices, React 19 frontend, RAG, IaC, CI/CD"
```

## 2. Create the GitHub repository and push
With the GitHub CLI:
```bash
gh auth login
gh repo create <your-org>/insura-safe --private --source=. --remote=origin --push
```
Without the CLI (create an empty private repo named `insura-safe` on github.com first, no README):
```bash
git remote add origin https://github.com/<your-org>/insura-safe.git
git push -u origin main
```

## 3. Branching model
```bash
git checkout -b develop && git push -u origin develop
git checkout -b feature/IS-123-risk-rules develop
# ... work ...
git add -A && git commit -m "feat(premium): configurable risk rules (REQ-POL-04)"
git push -u origin feature/IS-123-risk-rules
gh pr create --base develop --fill
```
Conventional commits (`feat|fix|docs|chore|refactor|test(scope): …`) feed release notes.
Releases: merge `develop` → `main`, then tag — the tag triggers the production path in `cd.yml`:
```bash
git checkout main && git pull
git tag -a v2.0.0 -m "InsuraSafe 2.0.0" && git push origin v2.0.0
```

## 4. Configure GitHub for the pipelines
1. **Branch protection** on `main` and `develop`: require PR, 2 approvals, CODEOWNERS, status checks `ci / *`.
2. **Environments**: `dev`, `prod-approval` (required reviewers = the approval gate), `prod`.
3. **OIDC to Azure** (no secrets): create an Entra app registration per environment and add federated credentials
   ```bash
   az ad app federated-credential create --id <app-id> --parameters '{"name":"gh-dev","issuer":"https://token.actions.githubusercontent.com","subject":"repo:<your-org>/insura-safe:environment:dev","audiences":["api://AzureADTokenExchange"]}'
   ```
   Grant it Contributor + User Access Administrator on the subscription (infra) or AcrPush + AKS RBAC Writer (apps).
4. **Environment variables** (Settings → Environments → Variables): `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`,
   `AZURE_SUBSCRIPTION_ID`, `ACR_NAME`, `DEV_ACR_NAME` (prod only), `PUBLIC_API_URL`, `VITE_AUTH_MODE`,
   `VITE_ENTRA_CLIENT_ID`, `VITE_ENTRA_AUTHORITY`.
5. Enable **Dependabot**, **secret scanning** and **code scanning** (CodeQL runs from `security.yml`).

## 5. Azure DevOps instead (or in addition)
```bash
az devops configure --defaults organization=https://dev.azure.com/<org> project=<project>
az repos create --name insura-safe
git remote add azure https://dev.azure.com/<org>/<project>/_git/insura-safe
git push -u azure main
az pipelines create --name insura-safe --yaml-path pipelines/azure-devops/azure-pipelines.yml --repository insura-safe --repository-type tfsgit --branch main
```
Then create service connections `sc-insurasafe-dev`/`sc-insurasafe-prod` (workload identity federation), variable
groups `insurasafe-dev`/`insurasafe-prod`, and environments `insurasafe-dev`/`insurasafe-prod` with an approval check.
