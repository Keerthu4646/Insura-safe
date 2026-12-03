\restrict MScWmEExcfl3AJWEZjcRvAnwTPRt3kdYI4Hdbof7VjXSZd8xfelL8sDT3CWwZd4
CREATE TABLE public.alembic_version (
    version_num character varying(32) NOT NULL
);
CREATE TABLE public.customer_refs (
    user_id character varying(40) NOT NULL,
    name character varying(160) NOT NULL,
    email character varying(254) NOT NULL,
    kyc_status character varying(10) NOT NULL
);
CREATE TABLE public.endorsements (
    id character varying(40) NOT NULL,
    policy_id character varying(40) NOT NULL,
    seq integer NOT NULL,
    type character varying(24) NOT NULL,
    changes jsonb NOT NULL,
    premium_delta numeric(14,2) NOT NULL,
    effective_date date NOT NULL,
    status character varying(20) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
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
CREATE TABLE public.policies (
    id character varying(40) NOT NULL,
    policy_no character varying(24) NOT NULL,
    proposal_id character varying(40) NOT NULL,
    customer_id character varying(40) NOT NULL,
    product_code character varying(20) NOT NULL,
    product_name character varying(120) NOT NULL,
    line character varying(24) NOT NULL,
    status character varying(12) NOT NULL,
    start_date date NOT NULL,
    end_date date NOT NULL,
    sum_insured numeric(14,2) NOT NULL,
    net_premium numeric(14,2) NOT NULL,
    total_premium numeric(14,2) NOT NULL,
    currency character varying(3) NOT NULL,
    payment_plan character varying(12) NOT NULL,
    coverages jsonb NOT NULL,
    riders jsonb NOT NULL,
    insured_details jsonb NOT NULL,
    exclusions jsonb NOT NULL,
    renewed_from_id character varying(40),
    renewal_notice_sent boolean NOT NULL,
    issued_at timestamp with time zone DEFAULT now() NOT NULL,
    tenant_id character varying(40) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer NOT NULL
);
CREATE TABLE public.policy_number_seq (
    line3 character varying(3) NOT NULL,
    year integer NOT NULL,
    last integer NOT NULL
);
CREATE TABLE public.policy_status_history (
    id bigint NOT NULL,
    entity_id character varying(40) NOT NULL,
    from_status character varying(20),
    to_status character varying(20) NOT NULL,
    reason character varying(200),
    actor_id character varying(60) NOT NULL,
    at timestamp with time zone DEFAULT now() NOT NULL
);
CREATE SEQUENCE public.policy_status_history_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.policy_status_history_id_seq OWNED BY public.policy_status_history.id;
CREATE TABLE public.products (
    code character varying(20) NOT NULL,
    line character varying(24) NOT NULL,
    name character varying(120) NOT NULL,
    summary text NOT NULL,
    product_version integer NOT NULL,
    coverages jsonb NOT NULL,
    riders jsonb NOT NULL,
    risk_schema jsonb NOT NULL,
    si_min numeric(14,2) NOT NULL,
    si_max numeric(14,2) NOT NULL,
    si_label character varying(60) NOT NULL,
    claim_types jsonb NOT NULL,
    claim_docs jsonb NOT NULL,
    exclusions jsonb NOT NULL,
    waiting jsonb,
    status character varying(12) NOT NULL,
    tenant_id character varying(40) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer NOT NULL
);
CREATE TABLE public.proposals (
    id character varying(40) NOT NULL,
    quote_id character varying(40) NOT NULL,
    quote_version integer NOT NULL,
    customer_id character varying(40) NOT NULL,
    product_code character varying(20) NOT NULL,
    status character varying(20) NOT NULL,
    risk_score integer NOT NULL,
    risk_reasons jsonb NOT NULL,
    sum_insured numeric(14,2) NOT NULL,
    net_premium numeric(14,2) NOT NULL,
    total_premium numeric(14,2) NOT NULL,
    currency character varying(3) NOT NULL,
    premium_breakdown jsonb NOT NULL,
    risk_details jsonb NOT NULL,
    riders jsonb NOT NULL,
    term_years integer NOT NULL,
    payment_plan character varying(12) NOT NULL,
    start_date date NOT NULL,
    declarations jsonb NOT NULL,
    decided_by character varying(40),
    decision character varying(24),
    decision_reason character varying(60),
    decision_notes text,
    exclusions jsonb NOT NULL,
    policy_id character varying(40),
    tenant_id character varying(40) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer NOT NULL
);
ALTER TABLE ONLY public.policy_status_history ALTER COLUMN id SET DEFAULT nextval('public.policy_status_history_id_seq'::regclass);
ALTER TABLE ONLY public.alembic_version
    ADD CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num);
ALTER TABLE ONLY public.customer_refs
    ADD CONSTRAINT customer_refs_pkey PRIMARY KEY (user_id);
ALTER TABLE ONLY public.endorsements
    ADD CONSTRAINT endorsements_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.endorsements
    ADD CONSTRAINT endorsements_policy_id_seq_key UNIQUE (policy_id, seq);
ALTER TABLE ONLY public.inbox
    ADD CONSTRAINT inbox_pkey PRIMARY KEY (event_id);
ALTER TABLE ONLY public.outbox
    ADD CONSTRAINT outbox_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.policies
    ADD CONSTRAINT policies_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.policies
    ADD CONSTRAINT policies_policy_no_key UNIQUE (policy_no);
ALTER TABLE ONLY public.policies
    ADD CONSTRAINT policies_proposal_id_key UNIQUE (proposal_id);
ALTER TABLE ONLY public.policy_number_seq
    ADD CONSTRAINT policy_number_seq_pkey PRIMARY KEY (line3, year);
ALTER TABLE ONLY public.policy_status_history
    ADD CONSTRAINT policy_status_history_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.products
    ADD CONSTRAINT products_pkey PRIMARY KEY (code);
ALTER TABLE ONLY public.proposals
    ADD CONSTRAINT proposals_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.proposals
    ADD CONSTRAINT proposals_quote_id_key UNIQUE (quote_id);
CREATE INDEX ix_endorsements_policy_id ON public.endorsements USING btree (policy_id);
CREATE INDEX ix_outbox_published_at ON public.outbox USING btree (published_at);
CREATE INDEX ix_policies_customer_id ON public.policies USING btree (customer_id);
CREATE INDEX ix_policies_status ON public.policies USING btree (status);
CREATE INDEX ix_policies_tenant_id ON public.policies USING btree (tenant_id);
CREATE INDEX ix_policy_status_history_entity_id ON public.policy_status_history USING btree (entity_id);
CREATE INDEX ix_products_tenant_id ON public.products USING btree (tenant_id);
CREATE INDEX ix_proposals_customer_id ON public.proposals USING btree (customer_id);
CREATE INDEX ix_proposals_status ON public.proposals USING btree (status);
CREATE INDEX ix_proposals_tenant_id ON public.proposals USING btree (tenant_id);
ALTER TABLE ONLY public.endorsements
    ADD CONSTRAINT endorsements_policy_id_fkey FOREIGN KEY (policy_id) REFERENCES public.policies(id);
ALTER TABLE ONLY public.policies
    ADD CONSTRAINT policies_proposal_id_fkey FOREIGN KEY (proposal_id) REFERENCES public.proposals(id);
\unrestrict MScWmEExcfl3AJWEZjcRvAnwTPRt3kdYI4Hdbof7VjXSZd8xfelL8sDT3CWwZd4
