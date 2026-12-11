--
-- PostgreSQL database dump
--


-- Dumped from database version 17.10 (Debian 17.10-1.pgdg13+1)
-- Dumped by pg_dump version 17.10 (Debian 17.10-1.pgdg13+1)

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: bucket_configs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.bucket_configs (
    bucket character varying NOT NULL,
    max_entries integer,
    max_total_bytes integer,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL
);


--
-- Name: cache_entries; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cache_entries (
    id integer NOT NULL,
    url character varying NOT NULL,
    bucket character varying NOT NULL,
    prefix character varying,
    content_hash character varying(64) NOT NULL,
    client_name character varying NOT NULL,
    created_at timestamp with time zone NOT NULL,
    retrieved_at timestamp with time zone,
    size_bytes integer
);


--
-- Name: cache_entries_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.cache_entries_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: cache_entries_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.cache_entries_id_seq OWNED BY public.cache_entries.id;


--
-- Name: render_metadata; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.render_metadata (
    id integer NOT NULL,
    url character varying NOT NULL,
    bucket character varying NOT NULL,
    cookies json,
    response_metadata json,
    updated_at timestamp with time zone NOT NULL
);


--
-- Name: render_metadata_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.render_metadata_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: render_metadata_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.render_metadata_id_seq OWNED BY public.render_metadata.id;


--
-- Name: cache_entries id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cache_entries ALTER COLUMN id SET DEFAULT nextval('public.cache_entries_id_seq'::regclass);


--
-- Name: render_metadata id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.render_metadata ALTER COLUMN id SET DEFAULT nextval('public.render_metadata_id_seq'::regclass);


--
-- Name: bucket_configs bucket_configs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bucket_configs
    ADD CONSTRAINT bucket_configs_pkey PRIMARY KEY (bucket);


--
-- Name: cache_entries cache_entries_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cache_entries
    ADD CONSTRAINT cache_entries_pkey PRIMARY KEY (id);


--
-- Name: render_metadata render_metadata_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.render_metadata
    ADD CONSTRAINT render_metadata_pkey PRIMARY KEY (id);


--
-- Name: render_metadata uq_render_metadata_url_bucket; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.render_metadata
    ADD CONSTRAINT uq_render_metadata_url_bucket UNIQUE (url, bucket);


--
-- Name: ix_cache_entries_bucket_url_created; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cache_entries_bucket_url_created ON public.cache_entries USING btree (bucket, url, created_at);


--
-- PostgreSQL database dump complete
--


