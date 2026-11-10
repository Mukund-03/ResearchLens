-- Storage configuration is applied with the application schema; all buckets private.
insert into storage.buckets(id,name,public,file_size_limit,allowed_mime_types) values
 ('research-pdfs','research-pdfs',false,50000000,array['application/pdf']),
 ('research-assets','research-assets',false,10000000,array['image/png']),
 ('profile-avatars','profile-avatars',false,2000000,array['image/png']);
create function researchlens_private.owns_object(b text,k text) returns boolean language sql stable security definer set search_path='' as $$
 select researchlens_private.active_user() and (
 (b='profile-avatars' and exists(select 1 from researchlens.profiles where user_id=auth.uid() and avatar_path=k)) or
 (b='research-pdfs' and exists(select 1 from researchlens.documents where source_key=k and researchlens_private.owns_document(id))) or
 (b='research-assets' and exists(select 1 from researchlens.document_elements e join researchlens.document_revisions r on r.id=e.revision_id join researchlens.documents d on d.active_revision_id=r.id where e.asset_key=k and researchlens_private.owns_document(d.id))))
$$;
create policy researchlens_private_download on storage.objects for select to authenticated using(researchlens_private.owns_object(bucket_id,name));
-- Uploads/deletes only through trusted backend/worker, with database scope locks.

revoke all on function researchlens_private.owns_object(text,text) from public,anon;
grant execute on function researchlens_private.owns_object(text,text) to authenticated;

