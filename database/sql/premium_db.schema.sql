\restrict ty6amsgfEzfdnXJ3hooCHA34iei4L8x6zqlizMFLulI2M5tTUdvGtVAN8oYqeWb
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
CREATE TABLE public.risk_rulesets (
    id character varying(40) NOT NULL,
    name character varying(80) NOT NULL,
    ruleset_version character varying(20) NOT NULL,
    status character varying(20) NOT NULL,
    effective_from date NOT NULL,
    effective_to date,
    definition jsonb NOT NULL,
    checksum character varying(64) NOT NULL,
    maker_id character varying(40) NOT NULL,
    checker_id character varying(40),
    tenant_id character varying(40) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer NOT NULL
);
CREATE TABLE public.rulesets (
    id character varying(40) NOT NULL,
    product_code character varying(20) NOT NULL,
    ruleset_version character varying(20) NOT NULL,
    status character varying(20) NOT NULL,
    effective_from date NOT NULL,
    effective_to date,
    definition jsonb NOT NULL,
    checksum character varying(64) NOT NULL,
    maker_id character varying(40) NOT NULL,
    checker_id character varying(40),
    comment character varying(500),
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
ALTER TABLE ONLY public.risk_rulesets
    ADD CONSTRAINT risk_rulesets_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.rulesets
    ADD CONSTRAINT rulesets_pkey PRIMARY KEY (id);
CREATE INDEX ix_outbox_published_at ON public.outbox USING btree (published_at);
CREATE INDEX ix_risk_rulesets_tenant_id ON public.risk_rulesets USING btree (tenant_id);
CREATE INDEX ix_rulesets_product_code ON public.rulesets USING btree (product_code);
CREATE INDEX ix_rulesets_tenant_id ON public.rulesets USING btree (tenant_id);
\unrestrict ty6amsgfEzfdnXJ3hooCHA34iei4L8x6zqlizMFLulI2M5tTUdvGtVAN8oYqeWb
