-- InsuraSafe local database bootstrap (runs once when the Postgres volume is created).
-- One logical database per service (database-per-service pattern). In Azure, Terraform creates these on
-- PostgreSQL Flexible Server with a separate login per service.
CREATE DATABASE identity_db;
CREATE DATABASE customer_db;
CREATE DATABASE policy_db;
CREATE DATABASE quote_db;
CREATE DATABASE premium_db;
CREATE DATABASE payment_db;
CREATE DATABASE claims_db;
CREATE DATABASE notification_db;
CREATE DATABASE document_db;
CREATE DATABASE rag_db;
CREATE DATABASE admin_db;
CREATE DATABASE audit_db;
CREATE DATABASE analytics_db;
CREATE DATABASE assistant_db;

\connect rag_db
CREATE EXTENSION IF NOT EXISTS vector;
