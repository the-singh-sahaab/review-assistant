-- Run once in the Supabase SQL editor before starting the hosted edition.
-- The backend connects as the database owner and isolates each user in a
-- dedicated Postgres schema. Browser clients only use Supabase Auth + Storage.

create schema if not exists extensions;
create extension if not exists vector with schema extensions;

-- Private bucket for original PDFs. Object paths are <auth-user-id>/<paper-id>.pdf.
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('reviews', 'reviews', false, 52428800, array['application/pdf'])
on conflict (id) do update
set public = false,
    file_size_limit = excluded.file_size_limit,
    allowed_mime_types = excluded.allowed_mime_types;

-- Owner-only object access. auth.uid() is derived from the caller's Supabase JWT;
-- the backend sends the signed-in user's token, never the service-role key.
drop policy if exists "litflow read own papers" on storage.objects;
create policy "litflow read own papers"
on storage.objects for select
to authenticated
using (
    bucket_id = 'reviews'
    and (storage.foldername(name))[1] = (select auth.uid()::text)
);

drop policy if exists "litflow upload own papers" on storage.objects;
create policy "litflow upload own papers"
on storage.objects for insert
to authenticated
with check (
    bucket_id = 'reviews'
    and (storage.foldername(name))[1] = (select auth.uid()::text)
);

drop policy if exists "litflow delete own papers" on storage.objects;
create policy "litflow delete own papers"
on storage.objects for delete
to authenticated
using (
    bucket_id = 'reviews'
    and (storage.foldername(name))[1] = (select auth.uid()::text)
);

-- Optional sanity check:
-- select id, public, file_size_limit, allowed_mime_types from storage.buckets where id = 'reviews';
