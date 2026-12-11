CREATE TABLE public.buckets (
    id integer NOT NULL,
    name character varying NOT NULL,
    pool_size integer,
    base_delay_ms integer,
    backoff_multiplier double precision,
    max_delay_ms integer,
    recovery_threshold integer,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_at timestamp without time zone DEFAULT now() NOT NULL
);
CREATE SEQUENCE public.buckets_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.buckets_id_seq OWNED BY public.buckets.id;
CREATE TABLE public.domains (
    id integer NOT NULL,
    name character varying NOT NULL,
    bucket_id integer,
    pool_size integer,
    base_delay_ms integer,
    backoff_multiplier double precision,
    max_delay_ms integer,
    recovery_threshold integer,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_at timestamp without time zone DEFAULT now() NOT NULL
);
CREATE SEQUENCE public.domains_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.domains_id_seq OWNED BY public.domains.id;
CREATE TABLE public.global_config (
    key character varying NOT NULL,
    value character varying NOT NULL,
    updated_at timestamp without time zone DEFAULT now() NOT NULL
);
CREATE TABLE public.robots_txt_cache (
    id integer NOT NULL,
    domain character varying NOT NULL,
    raw_content character varying,
    crawl_delay_ms integer,
    fetched_at timestamp without time zone,
    expires_at timestamp without time zone,
    checked_at timestamp without time zone,
    is_overridden boolean NOT NULL,
    override_delay_ms integer,
    original_crawl_delay_ms integer,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_at timestamp without time zone DEFAULT now() NOT NULL
);
CREATE SEQUENCE public.robots_txt_cache_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.robots_txt_cache_id_seq OWNED BY public.robots_txt_cache.id;
ALTER TABLE ONLY public.buckets ALTER COLUMN id SET DEFAULT nextval('public.buckets_id_seq'::regclass);
ALTER TABLE ONLY public.domains ALTER COLUMN id SET DEFAULT nextval('public.domains_id_seq'::regclass);
ALTER TABLE ONLY public.robots_txt_cache ALTER COLUMN id SET DEFAULT nextval('public.robots_txt_cache_id_seq'::regclass);
ALTER TABLE ONLY public.buckets
    ADD CONSTRAINT buckets_name_key UNIQUE (name);
ALTER TABLE ONLY public.buckets
    ADD CONSTRAINT buckets_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.domains
    ADD CONSTRAINT domains_name_key UNIQUE (name);
ALTER TABLE ONLY public.domains
    ADD CONSTRAINT domains_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.global_config
    ADD CONSTRAINT global_config_pkey PRIMARY KEY (key);
ALTER TABLE ONLY public.robots_txt_cache
    ADD CONSTRAINT robots_txt_cache_domain_key UNIQUE (domain);
ALTER TABLE ONLY public.robots_txt_cache
    ADD CONSTRAINT robots_txt_cache_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.domains
    ADD CONSTRAINT domains_bucket_id_fkey FOREIGN KEY (bucket_id) REFERENCES public.buckets(id) ON DELETE SET NULL;
