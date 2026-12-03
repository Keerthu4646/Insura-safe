\restrict lhiA6dJZkrB8jwY23l7fyj0218uu22JJmtDaZfHfglxYjWoSQvp3yjjVj9Mb10v
CREATE TABLE public.alembic_version (
    version_num character varying(32) NOT NULL
);
CREATE TABLE public.document_versions (
    id character varying(40) NOT NULL,
    document_id character varying(40) NOT NULL,
    version integer NOT NULL,
    container character varying(40) NOT NULL,
    blob_path character varying(400) NOT NULL,
    blob_version_id character varying(60),
    sha256 character varying(64) NOT NULL,
    size_bytes bigint NOT NULL,
    content_type character varying(60) NOT NULL,
    file_name character varying(200) NOT NULL,
    created_by character varying(60) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);
CREATE TABLE public.documents (
    id character varying(40) NOT NULL,
    owner_id character varying(40) NOT NULL,
    entity_type character varying(16) NOT NULL,
    entity_id character varying(40) NOT NULL,
    doc_type character varying(24) NOT NULL,
    category character varying(40),
    title character varying(200) NOT NULL,
    visibility character varying(16) NOT NULL,
    classification character varying(4) NOT NULL,
    current_version integer NOT NULL,
    legal_hold boolean NOT NULL,
    retain_until date,
    index_status character varying(10) NOT NULL,
    product_code character varying(20),
    policy_id character varying(40),
    source character varying(10) NOT NULL,
    deleted_at timestamp with time zone,
    tenant_id character varying(40) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer NOT NULL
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
ALTER TABLE ONLY public.alembic_version
    ADD CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num);
ALTER TABLE ONLY public.document_versions
    ADD CONSTRAINT document_versions_blob_path_key UNIQUE (blob_path);
ALTER TABLE ONLY public.document_versions
    ADD CONSTRAINT document_versions_document_id_version_key UNIQUE (document_id, version);
ALTER TABLE ONLY public.document_versions
    ADD CONSTRAINT document_versions_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.documents
    ADD CONSTRAINT documents_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.inbox
    ADD CONSTRAINT inbox_pkey PRIMARY KEY (event_id);
ALTER TABLE ONLY public.outbox
    ADD CONSTRAINT outbox_pkey PRIMARY KEY (id);
CREATE INDEX ix_document_versions_document_id ON public.document_versions USING btree (document_id);
CREATE INDEX ix_documents_entity_id ON public.documents USING btree (entity_id);
CREATE INDEX ix_documents_owner_id ON public.documents USING btree (owner_id);
CREATE INDEX ix_documents_policy_id ON public.documents USING btree (policy_id);
CREATE INDEX ix_documents_tenant_id ON public.documents USING btree (tenant_id);
CREATE INDEX ix_outbox_published_at ON public.outbox USING btree (published_at);
ALTER TABLE ONLY public.document_versions
    ADD CONSTRAINT document_versions_document_id_fkey FOREIGN KEY (document_id) REFERENCES public.documents(id);
\unrestrict lhiA6dJZkrB8jwY23l7fyj0218uu22JJmtDaZfHfglxYjWoSQvp3yjjVj9Mb10v
