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
-- Name: files; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.files (
    hash character varying(64) NOT NULL,
    file_path text NOT NULL,
    bucket character varying NOT NULL,
    prefix character varying,
    size_bytes integer,
    mime_type character varying,
    filename character varying,
    created_at timestamp with time zone NOT NULL,
    retrieved_at timestamp with time zone NOT NULL,
    meta_json text,
    client_name character varying
);


--
-- Name: url_map; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.url_map (
    id integer NOT NULL,
    url character varying NOT NULL,
    hash character varying(64) NOT NULL,
    seen_at timestamp with time zone NOT NULL
);


--
-- Name: url_map_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.url_map_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: url_map_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.url_map_id_seq OWNED BY public.url_map.id;


--
-- Name: url_map id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.url_map ALTER COLUMN id SET DEFAULT nextval('public.url_map_id_seq'::regclass);


--
-- Name: files files_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.files
    ADD CONSTRAINT files_pkey PRIMARY KEY (hash);


--
-- Name: url_map url_map_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.url_map
    ADD CONSTRAINT url_map_pkey PRIMARY KEY (id);


--
-- Name: idx_url_hash; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_url_hash ON public.url_map USING btree (hash);


--
-- Name: ix_url_map_url; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_url_map_url ON public.url_map USING btree (url);


--
-- Name: url_map url_map_hash_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.url_map
    ADD CONSTRAINT url_map_hash_fkey FOREIGN KEY (hash) REFERENCES public.files(hash) ON DELETE CASCADE;


--
-- PostgreSQL database dump complete
--


