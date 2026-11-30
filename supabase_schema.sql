-- Run this once in Supabase: SQL Editor > New query > Run
create table if not exists public.lc50_results (
  id           uuid primary key default gen_random_uuid(),
  user_id      uuid not null default auth.uid() references auth.users(id) on delete cascade,
  created_at   timestamptz not null default now(),
  label        text not null,
  exposure     text,
  unit         text,
  notes        text,
  input_data   jsonb not null,          -- {"doses":[{conc,n,d}], "control":{n,d}|null}
  lc50         double precision,
  lc50_lower   double precision,
  lc50_upper   double precision,
  slope        double precision,
  chi_square   double precision,
  p_value      double precision,
  summary      jsonb                    -- all LC values, intercept, SE, warnings
);

create index if not exists lc50_results_user_idx on public.lc50_results (user_id, created_at desc);

-- Row Level Security: each user sees and edits only their own rows
alter table public.lc50_results enable row level security;

create policy "select own" on public.lc50_results for select using (auth.uid() = user_id);
create policy "insert own" on public.lc50_results for insert with check (auth.uid() = user_id);
create policy "update own" on public.lc50_results for update using (auth.uid() = user_id);
create policy "delete own" on public.lc50_results for delete using (auth.uid() = user_id);
