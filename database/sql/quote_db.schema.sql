\restrict WMm3hej8bCz06tSNM1nEnMMPc7H0AbKMYobzOcYsem1qkKviNy2aHmRfUzMmokT
CREATE TABLE public.alembic_version (
    version_num character varying(32) NOT NULL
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
CREATE TABLE public.quote_versions (
    id character varying(40) NOT NULL,
    quote_id character varying(40) NOT NULL,
    version integer NOT NULL,
    sum_insured numeric(14,2) NOT NULL,
    term_years integer NOT NULL,
    payment_plan character varying(12) NOT NULL,
    riders jsonb NOT NULL,
    risk_details jsonb NOT NULL,
    premium jsonb NOT NULL,
    total_premium numeric(14,2) NOT NULL,
    ruleset_id character varying(40) NOT NULL
);
CREATE TABLE public.quotes (
    id character varying(40) NOT NULL,
    customer_id character varying(40) NOT NULL,
    customer_email character varying(254) NOT NULL,
    product_code character varying(20) NOT NULL,
    product_name character varying(120) NOT NULL,
    status character varying(12) NOT NULL,
    current_version integer NOT NULL,
    valid_until date NOT NULL,
    channel character varying(12) NOT NULL,
    renewal_of character varying(40),
    tenant_id character varying(40) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer NOT NULL
);
ALTER TABLE ONLY public.alembic_version
    ADD CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num);
ALTER TABLE ONLY public.inbox
    ADD CONSTRAINT inbox_pkey PRIMARY KEY (event_id);
ALTER TABLE ONLY public.outbox
    ADD CONSTRAINT outbox_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.quote_versions
    ADD CONSTRAINT quote_versions_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.quote_versions
    ADD CONSTRAINT quote_versions_quote_id_version_key UNIQUE (quote_id, version);
ALTER TABLE ONLY public.quotes
    ADD CONSTRAINT quotes_pkey PRIMARY KEY (id);
CREATE INDEX ix_outbox_published_at ON public.outbox USING btree (published_at);
CREATE INDEX ix_quote_versions_quote_id ON public.quote_versions USING btree (quote_id);
CREATE INDEX ix_quotes_customer_id ON public.quotes USING btree (customer_id);
CREATE INDEX ix_quotes_tenant_id ON public.quotes USING btree (tenant_id);
ALTER TABLE ONLY public.quote_versions
    ADD CONSTRAINT quote_versions_quote_id_fkey FOREIGN KEY (quote_id) REFERENCES public.quotes(id) ON DELETE CASCADE;
\unrestrict WMm3hej8bCz06tSNM1nEnMMPc7H0AbKMYobzOcYsem1qkKviNy2aHmRfUzMmokT
