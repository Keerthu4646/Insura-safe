\restrict TarhucravHVqbhcz9DhmBuu1acRwrRbswNIIIm5c4oYb5OfwgSn5mNAwSAq9x6L
CREATE FUNCTION public.audit_events_immutable() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
            BEGIN RAISE EXCEPTION 'audit_events is append-only'; END; $$;
CREATE TABLE public.alembic_version (
    version_num character varying(32) NOT NULL
);
CREATE TABLE public.audit_events (
    seq bigint NOT NULL,
    id character varying(40) NOT NULL,
    occurred_at character varying(40) NOT NULL,
    recorded_at timestamp with time zone DEFAULT now() NOT NULL,
    actor_id character varying(80) NOT NULL,
    action character varying(120) NOT NULL,
    entity_type character varying(40) NOT NULL,
    entity_id character varying(80) NOT NULL,
    correlation_id character varying(80) NOT NULL,
    source character varying(80) NOT NULL,
    payload_redacted jsonb NOT NULL,
    prev_hash character varying(64) NOT NULL,
    hash character varying(64) NOT NULL
);
CREATE SEQUENCE public.audit_events_seq_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.audit_events_seq_seq OWNED BY public.audit_events.seq;
CREATE TABLE public.exports (
    id character varying(40) NOT NULL,
    day date NOT NULL,
    blob_path character varying(300) NOT NULL,
    sha256 character varying(64) NOT NULL,
    records integer NOT NULL,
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
ALTER TABLE ONLY public.audit_events ALTER COLUMN seq SET DEFAULT nextval('public.audit_events_seq_seq'::regclass);
ALTER TABLE ONLY public.alembic_version
    ADD CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num);
ALTER TABLE ONLY public.audit_events
    ADD CONSTRAINT audit_events_id_key UNIQUE (id);
ALTER TABLE ONLY public.audit_events
    ADD CONSTRAINT audit_events_pkey PRIMARY KEY (seq);
ALTER TABLE ONLY public.exports
    ADD CONSTRAINT exports_day_key UNIQUE (day);
ALTER TABLE ONLY public.exports
    ADD CONSTRAINT exports_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.inbox
    ADD CONSTRAINT inbox_pkey PRIMARY KEY (event_id);
ALTER TABLE ONLY public.outbox
    ADD CONSTRAINT outbox_pkey PRIMARY KEY (id);
CREATE INDEX ix_audit_events_action ON public.audit_events USING btree (action);
CREATE INDEX ix_audit_events_actor_id ON public.audit_events USING btree (actor_id);
CREATE INDEX ix_audit_events_entity_id ON public.audit_events USING btree (entity_id);
CREATE INDEX ix_audit_events_occurred_at ON public.audit_events USING btree (occurred_at);
CREATE INDEX ix_outbox_published_at ON public.outbox USING btree (published_at);
CREATE TRIGGER trg_audit_immutable BEFORE DELETE OR UPDATE ON public.audit_events FOR EACH ROW EXECUTE FUNCTION public.audit_events_immutable();
\unrestrict TarhucravHVqbhcz9DhmBuu1acRwrRbswNIIIm5c4oYb5OfwgSn5mNAwSAq9x6L
