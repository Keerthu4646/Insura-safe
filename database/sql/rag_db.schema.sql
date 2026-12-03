\restrict J6j96CehnRGrnKzZyYD51E2e5ovxG4O0AEOf6ui7FE0KBxe7DUqUSBxsJhlu7SY
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;
COMMENT ON EXTENSION vector IS 'vector data type and ivfflat and hnsw access methods';
CREATE TABLE public.alembic_version (
    version_num character varying(32) NOT NULL
);
CREATE TABLE public.chunks (
    id character varying(40) NOT NULL,
    source_id character varying(40) NOT NULL,
    doc_id character varying(40) NOT NULL,
    doc_version integer NOT NULL,
    doc_type character varying(24) NOT NULL,
    title character varying(200) NOT NULL,
    owner_id character varying(40) NOT NULL,
    visibility character varying(16) NOT NULL,
    product_code character varying(20),
    policy_id character varying(40),
    is_latest boolean NOT NULL,
    ordinal integer NOT NULL,
    section_path character varying(300) NOT NULL,
    page_from integer NOT NULL,
    page_to integer NOT NULL,
    content text NOT NULL,
    token_count integer NOT NULL,
    embedding public.vector(384) NOT NULL,
    tsv tsvector GENERATED ALWAYS AS (to_tsvector('english'::regconfig, content)) STORED NOT NULL,
    meta jsonb NOT NULL
);
CREATE TABLE public.inbox (
    event_id character varying(40) NOT NULL,
    type character varying(120) NOT NULL,
    processed_at timestamp with time zone DEFAULT now() NOT NULL,
    error text
);
CREATE TABLE public.outbox (
    id character varying(40) NOT NULL,
    topic character varying(40) NOT NULL,
    type character varying(120) NOT NULL,
    payload jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    published_at timestamp with time zone,
    attempts integer NOT NULL
);
CREATE TABLE public.sources (
    id character varying(40) NOT NULL,
    doc_id character varying(40) NOT NULL,
    doc_version integer NOT NULL,
    doc_type character varying(24) NOT NULL,
    title character varying(200) NOT NULL,
    owner_id character varying(40) NOT NULL,
    visibility character varying(16) NOT NULL,
    product_code character varying(20),
    policy_id character varying(40),
    container character varying(40) NOT NULL,
    blob_path character varying(400) NOT NULL,
    is_latest boolean NOT NULL,
    status character varying(12) NOT NULL,
    chunk_count integer NOT NULL,
    embedding_model character varying(60) NOT NULL,
    error text
);
ALTER TABLE ONLY public.alembic_version
    ADD CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num);
ALTER TABLE ONLY public.chunks
    ADD CONSTRAINT chunks_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.inbox
    ADD CONSTRAINT inbox_pkey PRIMARY KEY (event_id);
ALTER TABLE ONLY public.outbox
    ADD CONSTRAINT outbox_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.sources
    ADD CONSTRAINT sources_pkey PRIMARY KEY (id);
CREATE INDEX ix_chunks_acl ON public.chunks USING btree (owner_id, visibility, is_latest);
CREATE INDEX ix_chunks_doc_id ON public.chunks USING btree (doc_id);
CREATE INDEX ix_chunks_hnsw ON public.chunks USING hnsw (embedding public.vector_cosine_ops) WITH (m='16', ef_construction='64');
CREATE INDEX ix_chunks_source_id ON public.chunks USING btree (source_id);
CREATE INDEX ix_chunks_tsv ON public.chunks USING gin (tsv);
CREATE INDEX ix_outbox_published_at ON public.outbox USING btree (published_at);
CREATE INDEX ix_sources_doc_id ON public.sources USING btree (doc_id);
ALTER TABLE ONLY public.chunks
    ADD CONSTRAINT chunks_source_id_fkey FOREIGN KEY (source_id) REFERENCES public.sources(id) ON DELETE CASCADE;
\unrestrict J6j96CehnRGrnKzZyYD51E2e5ovxG4O0AEOf6ui7FE0KBxe7DUqUSBxsJhlu7SY
