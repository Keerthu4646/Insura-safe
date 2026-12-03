\restrict ElhgHn5xn08724b3euplxkgClqSVNahQlKT7Tz8Eocn3rquFTwYx8u0tdEiynd6
CREATE TABLE public.alembic_version (
    version_num character varying(32) NOT NULL
);
CREATE TABLE public.approval_tasks (
    id character varying(40) NOT NULL,
    type character varying(30) NOT NULL,
    subject_ref character varying(60) NOT NULL,
    status character varying(10) NOT NULL,
    maker_id character varying(40) NOT NULL,
    required_role character varying(30) NOT NULL,
    summary text NOT NULL,
    details jsonb NOT NULL,
    decided_by character varying(40),
    decision character varying(10),
    comment text,
    due_at timestamp with time zone NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);
CREATE TABLE public.inbox (
    event_id character varying(40) NOT NULL,
    type character varying(120) NOT NULL,
    processed_at timestamp with time zone DEFAULT now() NOT NULL,
    error text
);
CREATE TABLE public.kv (
    key character varying(40) NOT NULL,
    value jsonb NOT NULL,
    version integer NOT NULL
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
ALTER TABLE ONLY public.approval_tasks
    ADD CONSTRAINT approval_tasks_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.inbox
    ADD CONSTRAINT inbox_pkey PRIMARY KEY (event_id);
ALTER TABLE ONLY public.kv
    ADD CONSTRAINT kv_pkey PRIMARY KEY (key);
ALTER TABLE ONLY public.outbox
    ADD CONSTRAINT outbox_pkey PRIMARY KEY (id);
CREATE INDEX ix_approval_tasks_status ON public.approval_tasks USING btree (status);
CREATE INDEX ix_approval_tasks_subject_ref ON public.approval_tasks USING btree (subject_ref);
CREATE INDEX ix_approval_tasks_type ON public.approval_tasks USING btree (type);
CREATE INDEX ix_outbox_published_at ON public.outbox USING btree (published_at);
\unrestrict ElhgHn5xn08724b3euplxkgClqSVNahQlKT7Tz8Eocn3rquFTwYx8u0tdEiynd6
