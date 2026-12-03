\restrict s5Xc6y7itU4XwCoLUmmi4tZPMk3bH8cLZFEyE0gOErm49yJyfEDepgCFjwHZjDJ
CREATE TABLE public.alembic_version (
    version_num character varying(32) NOT NULL
);
CREATE TABLE public.fact_ai (
    message_id character varying(40) NOT NULL,
    day date NOT NULL,
    tokens integer NOT NULL,
    grounded boolean NOT NULL,
    latency_ms integer NOT NULL
);
CREATE TABLE public.fact_claims (
    claim_id character varying(40) NOT NULL,
    claim_no character varying(20) NOT NULL,
    product_code character varying(20) NOT NULL,
    day date NOT NULL,
    amount_claimed numeric(14,2) NOT NULL,
    amount_approved numeric(14,2) NOT NULL,
    status character varying(24) NOT NULL,
    settled_day date
);
CREATE TABLE public.fact_payments (
    payment_id character varying(40) NOT NULL,
    day date NOT NULL,
    purpose character varying(16) NOT NULL,
    amount numeric(14,2) NOT NULL,
    kind character varying(10) NOT NULL
);
CREATE TABLE public.fact_policies (
    policy_id character varying(40) NOT NULL,
    policy_no character varying(24) NOT NULL,
    product_code character varying(20) NOT NULL,
    line character varying(24) NOT NULL,
    day date NOT NULL,
    gwp numeric(14,2) NOT NULL,
    status character varying(12) NOT NULL,
    end_date date NOT NULL,
    renewal_due boolean NOT NULL,
    renewed boolean NOT NULL
);
CREATE TABLE public.fact_quotes (
    quote_id character varying(40) NOT NULL,
    product_code character varying(20) NOT NULL,
    day date NOT NULL,
    total numeric(14,2) NOT NULL,
    accepted boolean NOT NULL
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
CREATE TABLE public.report_runs (
    id character varying(40) NOT NULL,
    type character varying(30) NOT NULL,
    fmt character varying(5) NOT NULL,
    status character varying(10) NOT NULL,
    blob_path character varying(300),
    requested_by character varying(40) NOT NULL,
    rows integer NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);
ALTER TABLE ONLY public.alembic_version
    ADD CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num);
ALTER TABLE ONLY public.fact_ai
    ADD CONSTRAINT fact_ai_pkey PRIMARY KEY (message_id);
ALTER TABLE ONLY public.fact_claims
    ADD CONSTRAINT fact_claims_pkey PRIMARY KEY (claim_id);
ALTER TABLE ONLY public.fact_payments
    ADD CONSTRAINT fact_payments_pkey PRIMARY KEY (payment_id);
ALTER TABLE ONLY public.fact_policies
    ADD CONSTRAINT fact_policies_pkey PRIMARY KEY (policy_id);
ALTER TABLE ONLY public.fact_quotes
    ADD CONSTRAINT fact_quotes_pkey PRIMARY KEY (quote_id);
ALTER TABLE ONLY public.inbox
    ADD CONSTRAINT inbox_pkey PRIMARY KEY (event_id);
ALTER TABLE ONLY public.outbox
    ADD CONSTRAINT outbox_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.report_runs
    ADD CONSTRAINT report_runs_pkey PRIMARY KEY (id);
CREATE INDEX ix_fact_ai_day ON public.fact_ai USING btree (day);
CREATE INDEX ix_fact_claims_day ON public.fact_claims USING btree (day);
CREATE INDEX ix_fact_payments_day ON public.fact_payments USING btree (day);
CREATE INDEX ix_fact_policies_day ON public.fact_policies USING btree (day);
CREATE INDEX ix_fact_policies_product_code ON public.fact_policies USING btree (product_code);
CREATE INDEX ix_fact_quotes_day ON public.fact_quotes USING btree (day);
CREATE INDEX ix_outbox_published_at ON public.outbox USING btree (published_at);
\unrestrict s5Xc6y7itU4XwCoLUmmi4tZPMk3bH8cLZFEyE0gOErm49yJyfEDepgCFjwHZjDJ
