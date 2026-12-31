-- Run this in your Supabase SQL Editor to enable cloud sync + Hybrid RAG (pgvector)

create extension if not exists vector;

create table if not exists public.ap_profile (
  id int primary key default 1,
  profile_json jsonb not null,
  updated_at timestamptz not null default now()
);

create table if not exists public.ap_qa_memory (
  id bigint generated always as identity primary key,
  question_normalized text unique not null,
  question_raw text not null,
  answer text not null,
  category text not null default 'general',
  is_job_specific boolean not null default false,
  job_url text not null default '',
  evidence_json jsonb not null default '[]'::jsonb,
  source text not null default 'user',
  created_at timestamptz not null default now()
);

create table if not exists public.ap_knowledge_chunks (
  id bigint generated always as identity primary key,
  category text not null,
  title text not null,
  content text not null,
  metadata_json jsonb not null default '{}'::jsonb,
  embedding vector(1536),
  created_at timestamptz not null default now()
);

create table if not exists public.ap_knowledge_graph (
  id bigint generated always as identity primary key,
  subject text not null,
  relation text not null,
  object text not null,
  source text not null default 'profile',
  created_at timestamptz not null default now()
);

create table if not exists public.ap_applications (
  id bigint generated always as identity primary key,
  job_title text not null,
  company text not null,
  job_url text not null,
  ats_platform text default '',
  match_score int default 0,
  status text not null default 'draft',
  created_at timestamptz not null default now()
);
