\restrict Pzg1kknywU0l6fGNGv4kvsKYJ0rKkWWgG1KOVbalWfT92xqUBFo5LNIwfVS4fcf
CREATE TABLE public.alembic_version (
    version_num character varying(32) NOT NULL
);
CREATE TABLE public.inbox (
    event_id character varying(40) NOT NULL,
    type character varying(120) NOT NULL,
    processed_at timestamp with time zone DEFAULT now() NOT NULL,
    error text
);
CREATE TABLE public.instalments (
    id character varying(40) NOT NULL,
    schedule_id character varying(40) NOT NULL,
    policy_id character varying(40) NOT NULL,
    seq integer NOT NULL,
    due_date date NOT NULL,
    amount numeric(14,2) NOT NULL,
    status character varying(10) NOT NULL,
    grace_until date NOT NULL,
    reminder_sent boolean NOT NULL,
    overdue_stage integer NOT NULL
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
CREATE TABLE public.payables (
    id character varying(40) NOT NULL,
    purpose character varying(16) NOT NULL,
    reference_id character varying(40) NOT NULL,
    customer_id character varying(40) NOT NULL,
    amount numeric(14,2) NOT NULL,
    currency character varying(3) NOT NULL,
    status character varying(12) NOT NULL,
    policy_id character varying(40),
    description character varying(200) NOT NULL,
    plan character varying(12) NOT NULL,
    annual_total numeric(14,2) NOT NULL,
    tenant_id character varying(40) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer NOT NULL
);
CREATE TABLE public.payment_intents (
    id character varying(40) NOT NULL,
    payable_id character varying(40) NOT NULL,
    purpose character varying(16) NOT NULL,
    reference_id character varying(40) NOT NULL,
    customer_id character varying(40) NOT NULL,
    amount numeric(14,2) NOT NULL,
    currency character varying(3) NOT NULL,
    method character varying(12) NOT NULL,
    provider character varying(20) NOT NULL,
    provider_ref character varying(60) NOT NULL,
    status character varying(12) NOT NULL,
    checkout_url character varying(300) NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    receipt_no character varying(30),
    policy_id character varying(40),
    failure_code character varying(40),
    tenant_id character varying(40) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer NOT NULL
);
CREATE TABLE public.payouts (
    id character varying(40) NOT NULL,
    claim_id character varying(40) NOT NULL,
    customer_id character varying(40) NOT NULL,
    amount numeric(14,2) NOT NULL,
    currency character varying(3) NOT NULL,
    status character varying(12) NOT NULL,
    at timestamp with time zone DEFAULT now() NOT NULL
);
CREATE TABLE public.premium_schedules (
    id character varying(40) NOT NULL,
    policy_id character varying(40) NOT NULL,
    customer_id character varying(40) NOT NULL,
    plan character varying(12) NOT NULL,
    total numeric(14,2) NOT NULL,
    currency character varying(3) NOT NULL
);
CREATE TABLE public.refunds (
    id character varying(40) NOT NULL,
    transaction_id character varying(40) NOT NULL,
    policy_id character varying(40),
    customer_id character varying(40) NOT NULL,
    amount numeric(14,2) NOT NULL,
    reason character varying(20) NOT NULL,
    status character varying(12) NOT NULL,
    at timestamp with time zone DEFAULT now() NOT NULL
);
CREATE TABLE public.transactions (
    id character varying(40) NOT NULL,
    intent_id character varying(40) NOT NULL,
    customer_id character varying(40) NOT NULL,
    policy_id character varying(40),
    proposal_id character varying(40),
    amount numeric(14,2) NOT NULL,
    currency character varying(3) NOT NULL,
    provider_txn_id character varying(60) NOT NULL,
    refunded numeric(14,2) NOT NULL,
    at timestamp with time zone DEFAULT now() NOT NULL
);
CREATE TABLE public.webhook_events (
    provider_event_id character varying(60) NOT NULL,
    provider character varying(20) NOT NULL,
    payload jsonb NOT NULL,
    signature_valid boolean NOT NULL,
    received_at timestamp with time zone DEFAULT now() NOT NULL
);
ALTER TABLE ONLY public.alembic_version
    ADD CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num);
ALTER TABLE ONLY public.inbox
    ADD CONSTRAINT inbox_pkey PRIMARY KEY (event_id);
ALTER TABLE ONLY public.instalments
    ADD CONSTRAINT instalments_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.outbox
    ADD CONSTRAINT outbox_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.payables
    ADD CONSTRAINT payables_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.payment_intents
    ADD CONSTRAINT payment_intents_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.payment_intents
    ADD CONSTRAINT payment_intents_provider_ref_key UNIQUE (provider_ref);
ALTER TABLE ONLY public.payouts
    ADD CONSTRAINT payouts_claim_id_key UNIQUE (claim_id);
ALTER TABLE ONLY public.payouts
    ADD CONSTRAINT payouts_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.premium_schedules
    ADD CONSTRAINT premium_schedules_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.premium_schedules
    ADD CONSTRAINT premium_schedules_policy_id_key UNIQUE (policy_id);
ALTER TABLE ONLY public.refunds
    ADD CONSTRAINT refunds_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT transactions_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT transactions_provider_txn_id_key UNIQUE (provider_txn_id);
ALTER TABLE ONLY public.webhook_events
    ADD CONSTRAINT webhook_events_pkey PRIMARY KEY (provider_event_id);
CREATE INDEX ix_instalments_policy_id ON public.instalments USING btree (policy_id);
CREATE INDEX ix_instalments_schedule_id ON public.instalments USING btree (schedule_id);
CREATE INDEX ix_outbox_published_at ON public.outbox USING btree (published_at);
CREATE INDEX ix_payables_customer_id ON public.payables USING btree (customer_id);
CREATE INDEX ix_payables_reference_id ON public.payables USING btree (reference_id);
CREATE INDEX ix_payables_tenant_id ON public.payables USING btree (tenant_id);
CREATE INDEX ix_payment_intents_customer_id ON public.payment_intents USING btree (customer_id);
CREATE INDEX ix_payment_intents_tenant_id ON public.payment_intents USING btree (tenant_id);
CREATE INDEX ix_premium_schedules_customer_id ON public.premium_schedules USING btree (customer_id);
CREATE INDEX ix_transactions_intent_id ON public.transactions USING btree (intent_id);
CREATE INDEX ix_transactions_policy_id ON public.transactions USING btree (policy_id);
ALTER TABLE ONLY public.instalments
    ADD CONSTRAINT instalments_schedule_id_fkey FOREIGN KEY (schedule_id) REFERENCES public.premium_schedules(id);
ALTER TABLE ONLY public.payment_intents
    ADD CONSTRAINT payment_intents_payable_id_fkey FOREIGN KEY (payable_id) REFERENCES public.payables(id);
ALTER TABLE ONLY public.refunds
    ADD CONSTRAINT refunds_transaction_id_fkey FOREIGN KEY (transaction_id) REFERENCES public.transactions(id);
ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT transactions_intent_id_fkey FOREIGN KEY (intent_id) REFERENCES public.payment_intents(id);
\unrestrict Pzg1kknywU0l6fGNGv4kvsKYJ0rKkWWgG1KOVbalWfT92xqUBFo5LNIwfVS4fcf
