# Azure SQL option

The platform runs on **Azure Database for PostgreSQL Flexible Server** by default. Three things depend on PostgreSQL:

| Dependency | Used by | Azure SQL equivalent |
|-----------|---------|----------------------|
| `pgvector` + HNSW index | rag-service (embeddings) | Azure AI Search vector index (`VECTOR_STORE=azure_ai_search`, planned adapter) or SQL `VECTOR` type (preview) |
| `tsvector` full-text + RRF hybrid search | rag-service | Azure AI Search hybrid (BM25 + vector) |
| `JSONB` columns (`JSONType`) | most services (rulesets, risk details, event payloads) | `NVARCHAR(MAX)` with `ISJSON` check — the shared `JSONType` already falls back to JSON text on non-PostgreSQL dialects |

## What the infrastructure already supports

`terraform/variables.tf` → `database_engine = "azuresql"` provisions an Azure SQL logical server (Entra-only auth,
public access disabled) and one serverless General Purpose database per service (`azurerm_mssql_database.db`). Bicep
deploys PostgreSQL only.

## Moving a service to Azure SQL

1. Add `aioodbc` + `pyodbc` to the service's `requirements.txt` and install ODBC Driver 18 in its Dockerfile.
2. `DATABASE_URL=mssql+aioodbc://@<server>.database.windows.net/<db>?driver=ODBC+Driver+18+for+SQL+Server&Authentication=ActiveDirectoryMsi`
   (Workload Identity; no password).
3. Regenerate the Alembic baseline against SQL Server (`alembic revision --autogenerate`), review identity/sequence and
   JSON columns, then run `alembic upgrade head`.
4. Re-run the unit tests and `tests/e2e/smoke_test.py`.

**Recommended split if your organisation standardises on Azure SQL:** move the OLTP services (identity, customer,
quote, premium, policy, claims, payment, notification, admin, audit) to Azure SQL and keep `rag_db` on PostgreSQL
(or switch RAG to Azure AI Search). The audit append-only trigger must be re-created as a SQL Server `INSTEAD OF`
trigger or replaced with SQL Server Ledger tables.
