\restrict kFhy4JopK02PzrFcRG7cK90BomaShq9C1IFgYpYbdoDTECdwasg0wa975QbaqKG
CREATE TABLE public.alembic_version (
    version_num character varying(32) NOT NULL
);
CREATE TABLE public.contacts (
    user_id character varying(40) NOT NULL,
    email character varying(254) NOT NULL,
    phone character varying(20),
    first_name character varying(80) NOT NULL
);
CREATE TABLE public.deliveries (
    id character varying(40) NOT NULL,
    notification_id character varying(40) NOT NULL,
    channel character varying(8) NOT NULL,
    status character varying(12) NOT NULL,
    attempts integer NOT NULL,
    error text,
    at timestamp with time zone DEFAULT now() NOT NULL
);
CREATE TABLE public.inbox (
    event_id character varying(40) NOT NULL,
    type character varying(120) NOT NULL,
    processed_at timestamp with time zone DEFAULT now() NOT NULL,
    error text
);
CREATE TABLE public.notifications (
    id character varying(40) NOT NULL,
    user_id character varying(40) NOT NULL,
    event_id character varying(40) NOT NULL,
    template_code character varying(40) NOT NULL,
    template_version integer NOT NULL,
    category character varying(16) NOT NULL,
    title character varying(200) NOT NULL,
    body text NOT NULL,
    link character varying(200),
    read boolean NOT NULL,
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
CREATE TABLE public.preferences (
    user_id character varying(40) NOT NULL,
    data jsonb NOT NULL
);
CREATE TABLE public.templates (
    id character varying(40) NOT NULL,
    code character varying(40) NOT NULL,
    category character varying(16) NOT NULL,
    channel character varying(8) NOT NULL,
    locale character varying(8) NOT NULL,
    subject character varying(200) NOT NULL,
    body text NOT NULL,
    version integer NOT NULL,
    status character varying(10) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);
ALTER TABLE ONLY public.alembic_version
    ADD CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num);
ALTER TABLE ONLY public.contacts
    ADD CONSTRAINT contacts_pkey PRIMARY KEY (user_id);
ALTER TABLE ONLY public.deliveries
    ADD CONSTRAINT deliveries_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.inbox
    ADD CONSTRAINT inbox_pkey PRIMARY KEY (event_id);
ALTER TABLE ONLY public.notifications
    ADD CONSTRAINT notifications_event_id_user_id_key UNIQUE (event_id, user_id);
ALTER TABLE ONLY public.notifications
    ADD CONSTRAINT notifications_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.outbox
    ADD CONSTRAINT outbox_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.preferences
    ADD CONSTRAINT preferences_pkey PRIMARY KEY (user_id);
ALTER TABLE ONLY public.templates
    ADD CONSTRAINT templates_code_channel_locale_version_key UNIQUE (code, channel, locale, version);
ALTER TABLE ONLY public.templates
    ADD CONSTRAINT templates_pkey PRIMARY KEY (id);
CREATE INDEX ix_deliveries_notification_id ON public.deliveries USING btree (notification_id);
CREATE INDEX ix_notifications_user_id ON public.notifications USING btree (user_id);
CREATE INDEX ix_outbox_published_at ON public.outbox USING btree (published_at);
CREATE INDEX ix_templates_code ON public.templates USING btree (code);
\unrestrict kFhy4JopK02PzrFcRG7cK90BomaShq9C1IFgYpYbdoDTECdwasg0wa975QbaqKG
