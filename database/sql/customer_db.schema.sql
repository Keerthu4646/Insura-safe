\restrict mZG4V7d3YJIhWtJ0mwNWp8H1PWO1gqkJOJYVGfZ18tB9XbeSBd1XNldx27xnwHz
CREATE TABLE public.addresses (
    id character varying(40) NOT NULL,
    customer_id character varying(40) NOT NULL,
    type character varying(20) NOT NULL,
    line1 character varying(120) NOT NULL,
    line2 character varying(120),
    city character varying(80) NOT NULL,
    state character varying(80),
    postal_code character varying(12) NOT NULL,
    country character varying(2) NOT NULL,
    is_primary boolean NOT NULL
);
CREATE TABLE public.alembic_version (
    version_num character varying(32) NOT NULL
);
CREATE TABLE public.consents (
    id character varying(40) NOT NULL,
    customer_id character varying(40) NOT NULL,
    purpose character varying(24) NOT NULL,
    granted boolean NOT NULL,
    policy_version character varying(20) NOT NULL,
    at timestamp with time zone NOT NULL
);
CREATE TABLE public.customers (
    id character varying(40) NOT NULL,
    user_id character varying(40) NOT NULL,
    first_name character varying(80) NOT NULL,
    last_name character varying(80) NOT NULL,
    email character varying(254) NOT NULL,
    phone_e164 character varying(20),
    dob date,
    gender character varying(12),
    national_id_enc bytea,
    national_id_last4 character varying(4),
    kyc_status character varying(10) NOT NULL,
    preferred_language character varying(8) NOT NULL,
    erasure_requested_at timestamp with time zone,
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
CREATE TABLE public.kyc_records (
    id character varying(40) NOT NULL,
    customer_id character varying(40) NOT NULL,
    method character varying(16) NOT NULL,
    id_type character varying(20) NOT NULL,
    status character varying(10) NOT NULL,
    document_ref character varying(40),
    verified_at timestamp with time zone
);
CREATE TABLE public.nominees (
    id character varying(40) NOT NULL,
    customer_id character varying(40) NOT NULL,
    name character varying(120) NOT NULL,
    relationship character varying(12) NOT NULL,
    dob date,
    share_pct numeric(5,2) NOT NULL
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
ALTER TABLE ONLY public.addresses
    ADD CONSTRAINT addresses_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.alembic_version
    ADD CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num);
ALTER TABLE ONLY public.consents
    ADD CONSTRAINT consents_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.customers
    ADD CONSTRAINT customers_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.inbox
    ADD CONSTRAINT inbox_pkey PRIMARY KEY (event_id);
ALTER TABLE ONLY public.kyc_records
    ADD CONSTRAINT kyc_records_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.nominees
    ADD CONSTRAINT nominees_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.outbox
    ADD CONSTRAINT outbox_pkey PRIMARY KEY (id);
CREATE INDEX ix_addresses_customer_id ON public.addresses USING btree (customer_id);
CREATE INDEX ix_consents_customer_id ON public.consents USING btree (customer_id);
CREATE INDEX ix_customers_tenant_id ON public.customers USING btree (tenant_id);
CREATE UNIQUE INDEX ix_customers_user_id ON public.customers USING btree (user_id);
CREATE INDEX ix_kyc_records_customer_id ON public.kyc_records USING btree (customer_id);
CREATE INDEX ix_nominees_customer_id ON public.nominees USING btree (customer_id);
CREATE INDEX ix_outbox_published_at ON public.outbox USING btree (published_at);
ALTER TABLE ONLY public.addresses
    ADD CONSTRAINT addresses_customer_id_fkey FOREIGN KEY (customer_id) REFERENCES public.customers(id) ON DELETE CASCADE;
ALTER TABLE ONLY public.consents
    ADD CONSTRAINT consents_customer_id_fkey FOREIGN KEY (customer_id) REFERENCES public.customers(id) ON DELETE CASCADE;
ALTER TABLE ONLY public.kyc_records
    ADD CONSTRAINT kyc_records_customer_id_fkey FOREIGN KEY (customer_id) REFERENCES public.customers(id) ON DELETE CASCADE;
ALTER TABLE ONLY public.nominees
    ADD CONSTRAINT nominees_customer_id_fkey FOREIGN KEY (customer_id) REFERENCES public.customers(id) ON DELETE CASCADE;
\unrestrict mZG4V7d3YJIhWtJ0mwNWp8H1PWO1gqkJOJYVGfZ18tB9XbeSBd1XNldx27xnwHz
