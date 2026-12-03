# Run InsuraSafe on Windows (PowerShell)

The whole platform runs on your PC with Docker: 15 microservices, the React app, PostgreSQL + pgvector, Redis,
an Azure Blob Storage emulator (Azurite) and a local mail catcher (Mailpit). No Azure account is needed to try it.

## 1. Install (one time)

| Tool | Why | Get it |
|------|-----|--------|
| **Docker Desktop for Windows** (WSL 2 backend) | runs all containers | https://www.docker.com/products/docker-desktop/ |
| Python 3.10+ *(optional)* | only for the automated end-to-end test | https://www.python.org/downloads/ — tick **Add python.exe to PATH** |

After installing Docker Desktop: open it, wait for **Engine running**, then go to
**Settings → Resources** and give it at least **8 GB memory** (12 GB recommended).

## 2. Unzip

```powershell
cd $HOME\Downloads
Expand-Archive .\insura-safe.zip -DestinationPath . -Force
cd .\insura-safe          # the folder that contains run.ps1, services, frontend ...
dir
```
> If `dir` shows only another `insura-safe` folder, run `cd .\insura-safe` once more.

## 3. Start

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass   # allows run.ps1 in this window only
.\run.ps1 up
```
The first run downloads base images and builds 16 containers — **10–20 minutes**. Later starts take under a minute.
When it prints **InsuraSafe is running**, open:

| What | URL |
|------|-----|
| **App** (customer portal + admin console) | http://localhost:3000 |
| API gateway | http://localhost:8000/v1/products |
| E-mails sent by the platform | http://localhost:8025 |

## 4. Log in (demo accounts, local only)

Password for all: **`InsuraSafe@2026`**

| E-mail | What you can do |
|--------|-----------------|
| `customer@insurasafe.local` | quotes, buy & pay, policies, claims, documents, AI assistant |
| `admin@insurasafe.local` | users, documents/RAG, notifications, dashboard (also SUPER_ADMIN) |
| `underwriter@insurasafe.local` | approve referred proposals |
| `adjuster@insurasafe.local` / `claimsmanager@insurasafe.local` | assess and decide claims |
| `pricing@insurasafe.local` → `actuary@insurasafe.local` | draft → approve & publish premium rules (maker-checker) |
| `finance@`, `analyst@`, `auditor@`, `support@insurasafe.local` | refunds, reports, audit log, support |

You can also register a new customer on the sign-in page.

### A 5-minute tour
1. Sign in as the customer → **Profile & KYC** → *Verify identity* (any PAN-like value, e.g. `ABCDE1234F`).
2. **Products & quotes** → pick *Private Car Comprehensive* → *Calculate premium* (see the itemised breakdown).
3. **My quotes** → *Buy* → tick the declaration → *Submit proposal* → *Pay now* → *Pay successfully* (test gateway).
4. **My policies** → open the policy → download the **Policy Schedule** PDF (stored and versioned in Blob storage).
5. **AI assistant** → ask *"What is excluded under my car policy?"* — the answer cites the wording and your schedule.
6. **Claims** → *Make a claim* → upload a photo for each required document.
7. Sign in as `adjuster@…` → **Claims desk** → assess → decide. The customer sees **SETTLED** and a settlement letter.

## 5. Everyday commands

```powershell
.\run.ps1 status                 # health of every container
.\run.ps1 logs policy-service    # follow one service's logs (Ctrl+C to stop)
.\run.ps1 test                   # end-to-end smoke test (70 checks)
.\run.ps1 down                   # stop, keep data
.\run.ps1 reset                  # stop and delete ALL local data
```
Without the script: `docker compose -f infrastructure\docker-compose.yml --env-file infrastructure\.env up -d --build`

## 5a. Frontend tests and sample data

```powershell
cd frontend
npm ci                      # first time (set $env:CYPRESS_INSTALL_BINARY=0 to skip the Cypress download)
npm test                    # Jest unit tests
npm run typecheck           # Lint Command for the frontend
npx cypress install; npm run e2e    # Cypress E2E against http://localhost:3000 (stack must be up)
cd ..
python tools\generate_sample_data.py --customers 25    # realistic data in every database, through the real APIs
```

## 5b. Deploy to Azure from Windows

See [docs/DEPLOY-TO-AZURE.md](docs/DEPLOY-TO-AZURE.md). PowerShell 7 equivalent of the bash script:
`.\infrastructure\scripts\deploy.ps1 -Env dev -Tag <git-sha> -What all`

## 6. Use Azure AI Foundry (optional)

By default the assistant runs in **local-extractive** mode (grounded answers built from retrieved passages, no LLM) and
embeddings use a local hashing model, so everything works offline. To use your Azure AI Foundry deployments, edit
`infrastructure\.env`:

```
AI_FOUNDRY_ENDPOINT=https://<your-resource>.openai.azure.com
AI_FOUNDRY_API_KEY=<key>
AI_CHAT_DEPLOYMENT=<your chat model deployment name>
AI_EMBEDDING_DEPLOYMENT=<your embedding deployment name>
AI_EMBEDDING_DIMENSIONS=1536
```
Then run `.\run.ps1 reset` and `.\run.ps1 up` (reset is needed once because the vector column size changes), or keep
data and call *Documents & RAG → Run re-index* as admin after recreating the `rag_db` database.

## 7. Troubleshooting

| Symptom | Fix |
|---------|-----|
| `running scripts is disabled on this system` | `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` |
| `Docker Desktop is not running` | start Docker Desktop, wait for *Engine running* |
| `port is already allocated` (5432, 6379, 8000, 3000) | stop the other program (often a local PostgreSQL) or change the left-hand port in `infrastructure\docker-compose.yml` |
| A service keeps restarting | `.\run.ps1 logs <service>`; most often not enough Docker memory |
| Build fails with `killed` / out of memory | raise Docker memory to 8–12 GB |
| App opens but sign-in fails right after `up` | services are still starting — wait 30 s and retry |
| Downloads don't open | make sure port 10000 (Azurite) is free; downloads use short-lived links to `localhost:10000` |
