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
-- Name: image_entries; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.image_entries (
    id integer NOT NULL,
    bucket character varying NOT NULL,
    prefix character varying,
    url character varying,
    hash character varying(64),
    mime_type character varying,
    size_bytes integer,
    filename character varying,
    width integer,
    height integer,
    perceptual_hash character varying(16),
    file_extension character varying(10),
    client_name character varying,
    created_at timestamp with time zone,
    retrieved_at timestamp with time zone,
    meta_json text
);


--
-- Name: image_entries_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.image_entries_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: image_entries_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.image_entries_id_seq OWNED BY public.image_entries.id;


--
-- Name: image_entries id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.image_entries ALTER COLUMN id SET DEFAULT nextval('public.image_entries_id_seq'::regclass);


--
-- Name: image_entries image_entries_bucket_hash_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.image_entries
    ADD CONSTRAINT image_entries_bucket_hash_key UNIQUE (bucket, hash);


--
-- Name: image_entries image_entries_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.image_entries
    ADD CONSTRAINT image_entries_pkey PRIMARY KEY (id);


--
-- Name: ix_image_entries_hash; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_image_entries_hash ON public.image_entries USING btree (hash);


--
-- Name: ix_image_entries_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_image_entries_id ON public.image_entries USING btree (id);


--
-- Name: ix_image_entries_url; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_image_entries_url ON public.image_entries USING btree (url);


--
-- PostgreSQL database dump complete
--


