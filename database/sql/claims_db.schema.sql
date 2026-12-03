\restrict b3UvDzuYaQrW56rS2NspGh0OJUmWpN98RUb9HRt1Ge9tD2SeH3fmASoLJItdC2T
CREATE TABLE public.alembic_version (
    version_num character varying(32) NOT NULL
);
CREATE TABLE public.claim_no_seq (
    year integer NOT NULL,
    last integer NOT NULL
);
CREATE SEQUENCE public.claim_no_seq_year_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.claim_no_seq_year_seq OWNED BY public.claim_no_seq.year;
CREATE TABLE public.claim_status_history (
    id bigint NOT NULL,
    claim_id character varying(40) NOT NULL,
    from_status character varying(24),
    to_status character varying(24) NOT NULL,
    note text,
    actor_id character varying(60) NOT NULL,
    at timestamp with time zone DEFAULT now() NOT NULL
);
CREATE SEQUENCE public.claim_status_history_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.claim_status_history_id_seq OWNED BY public.claim_status_history.id;
CREATE TABLE public.claims (
    id character varying(40) NOT NULL,
    claim_no character varying(20) NOT NULL,
    policy_id character varying(40) NOT NULL,
    policy_no character varying(24) NOT NULL,
    customer_id character varying(40) NOT NULL,
    product_code character varying(20) NOT NULL,
    claim_type character varying(40) NOT NULL,
    loss_date date NOT NULL,
    loss_location character varying(200),
    description text NOT NULL,
    reported_at timestamp with time zone NOT NULL,
    status character varying(24) NOT NULL,
    amount_claimed numeric(14,2) NOT NULL,
    amount_assessed numeric(14,2),
    amount_approved numeric(14,2),
    currency character varying(3) NOT NULL,
    items jsonb NOT NULL,
    required_documents jsonb NOT NULL,
    flags jsonb NOT NULL,
    reason_codes jsonb NOT NULL,
    assigned_to character varying(40),
    fraud_score integer NOT NULL,
    route character varying(12) NOT NULL,
    sla_due_at timestamp with time zone NOT NULL,
    assessment jsonb,
    pending_decision jsonb,
    decided_by character varying(40),
    second_approver character varying(40),
    payout_id character varying(40),
    extra jsonb NOT NULL,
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
CREATE TABLE public.policy_refs (
    policy_id character varying(40) NOT NULL,
    policy_no character varying(24) NOT NULL,
    customer_id character varying(40) NOT NULL,
    product_code character varying(20) NOT NULL,
    product_name character varying(120) NOT NULL,
    line character varying(24) NOT NULL,
    status character varying(12) NOT NULL,
    start_date date NOT NULL,
    end_date date NOT NULL,
    sum_insured numeric(14,2) NOT NULL,
    remaining_si numeric(14,2) NOT NULL,
    currency character varying(3) NOT NULL,
    lapsed_on date
);
ALTER TABLE ONLY public.claim_no_seq ALTER COLUMN year SET DEFAULT nextval('public.claim_no_seq_year_seq'::regclass);
ALTER TABLE ONLY public.claim_status_history ALTER COLUMN id SET DEFAULT nextval('public.claim_status_history_id_seq'::regclass);
ALTER TABLE ONLY public.alembic_version
    ADD CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num);
ALTER TABLE ONLY public.claim_no_seq
    ADD CONSTRAINT claim_no_seq_pkey PRIMARY KEY (year);
ALTER TABLE ONLY public.claim_status_history
    ADD CONSTRAINT claim_status_history_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.claims
    ADD CONSTRAINT claims_claim_no_key UNIQUE (claim_no);
ALTER TABLE ONLY public.claims
    ADD CONSTRAINT claims_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.inbox
    ADD CONSTRAINT inbox_pkey PRIMARY KEY (event_id);
ALTER TABLE ONLY public.outbox
    ADD CONSTRAINT outbox_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.policy_refs
    ADD CONSTRAINT policy_refs_pkey PRIMARY KEY (policy_id);
CREATE INDEX ix_claim_status_history_claim_id ON public.claim_status_history USING btree (claim_id);
CREATE INDEX ix_claims_customer_id ON public.claims USING btree (customer_id);
CREATE INDEX ix_claims_policy_id ON public.claims USING btree (policy_id);
CREATE INDEX ix_claims_status ON public.claims USING btree (status);
CREATE INDEX ix_claims_tenant_id ON public.claims USING btree (tenant_id);
CREATE INDEX ix_outbox_published_at ON public.outbox USING btree (published_at);
CREATE INDEX ix_policy_refs_customer_id ON public.policy_refs USING btree (customer_id);
CREATE INDEX ix_policy_refs_policy_no ON public.policy_refs USING btree (policy_no);
\unrestrict b3UvDzuYaQrW56rS2NspGh0OJUmWpN98RUb9HRt1Ge9tD2SeH3fmASoLJItdC2T
