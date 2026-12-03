# Database assets

Every service owns one PostgreSQL 16 database (database-per-service). **Alembic is the source of truth** for schema;
the SQL files here are generated snapshots for DBAs, reviews and environments without Python tooling.

| Path | Content | How to use |
|------|---------|-----------|
| `sql/00_create_databases.sql` | creates the 14 databases and the `vector` extension in `rag_db` | `psql -U postgres -f sql/00_create_databases.sql` |
| `sql/<db>.schema.sql` | `pg_dump --schema-only` after `alembic upgrade head` | read-only reference / DBA review |
| `seed/policy_db.products.sql` | 19 products (catalog, risk schemas, coverages, claim documents) | after migrations |
| `seed/premium_db.rulesets.sql` | 19 published premium rulesets + underwriting risk ruleset `2026.1` | after migrations |
| `seed/notification_db.templates.sql` | e-mail/SMS/in-app templates | after migrations |
| `../services/<svc>/migrations/` | Alembic environment and `0001_initial_schema.py` per service | `alembic upgrade head` |

Services also seed this reference data themselves on first start (idempotent), so the seed files are only needed when
you load a database out-of-band.

## Migrations
```bash
cd services/policy-service
export DATABASE_URL=postgresql+asyncpg://insurasafe:insurasafe@localhost:5432/policy_db
alembic upgrade head          # apply
alembic check                 # fails if models and migrations drift (CI gate)
alembic revision --autogenerate -m "add endorsement reason"   # new migration — review, expand/contract only
alembic downgrade -1          # roll back one step
```
In Docker Compose and AKS migrations run automatically (`RUN_MIGRATIONS=true` / Helm pre-upgrade Job) and
`AUTO_CREATE_SCHEMA=false`.

## Sample data (every database)
```bash
python tools/generate_sample_data.py --base http://localhost:8000 --customers 25 --seed 7
```
Drives the public API, so every database receives consistent data through the real business flows: users & customers
(identity, customer), quotes & premium calculations (quote, premium), proposals & policies (policy), payments,
invoices & instalment schedules (payment), claims (claims), generated documents & RAG chunks (document, rag),
notifications, approvals, analytics read models, AI conversations and the audit chain.
