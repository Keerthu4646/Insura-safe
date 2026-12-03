\restrict gkhpogUEizUK9ls0V75vs99nVzde49lKo4aL0tE9da566OdmPmWMiNtNngikTwr
CREATE TABLE public.alembic_version (
    version_num character varying(32) NOT NULL
);
CREATE TABLE public.conversations (
    id character varying(40) NOT NULL,
    user_id character varying(40) NOT NULL,
    title character varying(120) NOT NULL,
    status character varying(12) NOT NULL,
    context jsonb NOT NULL,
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
CREATE TABLE public.messages (
    id character varying(40) NOT NULL,
    conversation_id character varying(40) NOT NULL,
    role character varying(10) NOT NULL,
    content text NOT NULL,
    citations jsonb NOT NULL,
    grounded boolean NOT NULL,
    guardrail_flags jsonb NOT NULL,
    suggested_actions jsonb NOT NULL,
    tokens_in integer NOT NULL,
    tokens_out integer NOT NULL,
    latency_ms integer NOT NULL,
    rating character varying(4),
    feedback text,
    created_at timestamp with time zone DEFAULT now() NOT NULL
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
ALTER TABLE ONLY public.conversations
    ADD CONSTRAINT conversations_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.inbox
    ADD CONSTRAINT inbox_pkey PRIMARY KEY (event_id);
ALTER TABLE ONLY public.messages
    ADD CONSTRAINT messages_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.outbox
    ADD CONSTRAINT outbox_pkey PRIMARY KEY (id);
CREATE INDEX ix_conversations_tenant_id ON public.conversations USING btree (tenant_id);
CREATE INDEX ix_conversations_user_id ON public.conversations USING btree (user_id);
CREATE INDEX ix_messages_conversation_id ON public.messages USING btree (conversation_id);
CREATE INDEX ix_outbox_published_at ON public.outbox USING btree (published_at);
ALTER TABLE ONLY public.messages
    ADD CONSTRAINT messages_conversation_id_fkey FOREIGN KEY (conversation_id) REFERENCES public.conversations(id) ON DELETE CASCADE;
\unrestrict gkhpogUEizUK9ls0V75vs99nVzde49lKo4aL0tE9da566OdmPmWMiNtNngikTwr
