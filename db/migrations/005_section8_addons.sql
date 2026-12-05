-- LeadOS 005 — optional add-ons (meetings, company brain, WhatsApp inbound,
-- reactivation drafts, review and referral drafts).
-- Run this whole file in the Supabase SQL editor AFTER 004_voice_consent_intake.sql.
--
-- Every new table is owner-only. Nothing here disables row level security
-- or grants the anon role. The Railway API uses the service_role key, which
-- bypasses row level security. Client-facing messages stay drafts: the
-- followup_drafts.sent column is constrained to false.

alter table public.leads add column if not exists quoted_at timestamptz;
alter table public.leads add column if not exists bound_at timestamptz;
alter table public.leads add column if not exists bound_by text;

alter table public.leads drop constraint if exists leads_bound_by_owner;
alter table public.leads add constraint leads_bound_by_owner
  check (bound_at is null or bound_by = 'owner');

alter table public.followup_drafts add column if not exists kind text not null default 'followup';
alter table public.followup_drafts add column if not exists channel text not null default 'sms';
alter table public.followup_drafts add column if not exists discarded_at timestamptz;
alter table public.followup_drafts add column if not exists sent boolean not null default false;

do $$
declare
  r record;
begin
  for r in
    select con.conname
    from pg_constraint con
    join pg_class rel on rel.oid = con.conrelid
    join pg_namespace nsp on nsp.oid = rel.relnamespace
    where nsp.nspname = 'public'
      and rel.relname = 'followup_drafts'
      and con.contype = 'c'
      and (
        pg_get_constraintdef(con.oid) ilike '%status%'
        or pg_get_constraintdef(con.oid) ilike '%sent%'
        or pg_get_constraintdef(con.oid) ilike '%kind%'
      )
  loop
    execute format('alter table public.followup_drafts drop constraint %I', r.conname);
  end loop;
end $$;

alter table public.followup_drafts add constraint followup_drafts_status_check
  check (status in ('draft', 'approved', 'discarded'));
alter table public.followup_drafts add constraint followup_drafts_sent_false
  check (sent = false);
alter table public.followup_drafts add constraint followup_drafts_kind_check
  check (kind in (
    'followup',
    'meeting_reminder',
    'meeting_noshow',
    'reactivation',
    'review_request',
    'referral_request'
  ));

create table if not exists public.addon_flags (
  name text primary key,
  enabled boolean not null default false,
  updated_at timestamptz not null default now()
);

insert into public.addon_flags (name, enabled)
values
  ('meetings', false),
  ('company_brain', false),
  ('whatsapp', false),
  ('reactivation', false),
  ('reviews', false)
on conflict (name) do nothing;

create table if not exists public.meetings (
  id uuid primary key default gen_random_uuid(),
  lead_id text not null,
  scheduled_at timestamptz not null,
  status text not null default 'scheduled'
    check (status in ('scheduled', 'no_show', 'completed', 'cancelled')),
  notes text,
  created_at timestamptz not null default now()
);

create index if not exists meetings_lead_idx on public.meetings (lead_id);

create table if not exists public.brain_documents (
  id uuid primary key default gen_random_uuid(),
  title text not null,
  body text not null,
  uploaded_at timestamptz not null default now()
);

create table if not exists public.suppression (
  id uuid primary key default gen_random_uuid(),
  phone text,
  email text,
  reason text not null,
  created_at timestamptz not null default now()
);

create unique index if not exists suppression_phone_unique
  on public.suppression (phone)
  where phone is not null and phone <> '';

create table if not exists public.whatsapp_inbound (
  id uuid primary key default gen_random_uuid(),
  message_id text,
  from_phone text,
  body text,
  lead_id text,
  received_at timestamptz not null default now()
);

create unique index if not exists whatsapp_inbound_message_unique
  on public.whatsapp_inbound (message_id)
  where message_id is not null and message_id <> '';

-- Owner-only policies. Repeat the 004 pattern for every new table.

alter table public.addon_flags enable row level security;
alter table public.addon_flags force row level security;
revoke all on table public.addon_flags from public;
revoke all on table public.addon_flags from anon;
revoke all on table public.addon_flags from authenticated;
drop policy if exists addon_flags_owner_all on public.addon_flags;
create policy addon_flags_owner_all on public.addon_flags
  for all to authenticated
  using (public.current_user_is_owner())
  with check (public.current_user_is_owner());
grant select, insert, update, delete on table public.addon_flags to authenticated;

alter table public.meetings enable row level security;
alter table public.meetings force row level security;
revoke all on table public.meetings from public;
revoke all on table public.meetings from anon;
revoke all on table public.meetings from authenticated;
drop policy if exists meetings_owner_all on public.meetings;
create policy meetings_owner_all on public.meetings
  for all to authenticated
  using (public.current_user_is_owner())
  with check (public.current_user_is_owner());
grant select, insert, update, delete on table public.meetings to authenticated;

alter table public.brain_documents enable row level security;
alter table public.brain_documents force row level security;
revoke all on table public.brain_documents from public;
revoke all on table public.brain_documents from anon;
revoke all on table public.brain_documents from authenticated;
drop policy if exists brain_documents_owner_all on public.brain_documents;
create policy brain_documents_owner_all on public.brain_documents
  for all to authenticated
  using (public.current_user_is_owner())
  with check (public.current_user_is_owner());
grant select, insert, update, delete on table public.brain_documents to authenticated;

alter table public.suppression enable row level security;
alter table public.suppression force row level security;
revoke all on table public.suppression from public;
revoke all on table public.suppression from anon;
revoke all on table public.suppression from authenticated;
drop policy if exists suppression_owner_all on public.suppression;
create policy suppression_owner_all on public.suppression
  for all to authenticated
  using (public.current_user_is_owner())
  with check (public.current_user_is_owner());
grant select, insert, update, delete on table public.suppression to authenticated;

alter table public.whatsapp_inbound enable row level security;
alter table public.whatsapp_inbound force row level security;
revoke all on table public.whatsapp_inbound from public;
revoke all on table public.whatsapp_inbound from anon;
revoke all on table public.whatsapp_inbound from authenticated;
drop policy if exists whatsapp_inbound_owner_all on public.whatsapp_inbound;
create policy whatsapp_inbound_owner_all on public.whatsapp_inbound
  for all to authenticated
  using (public.current_user_is_owner())
  with check (public.current_user_is_owner());
grant select, insert, update, delete on table public.whatsapp_inbound to authenticated;
