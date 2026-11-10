create function researchlens_private.lock_cleanup_document(d uuid) returns void language plpgsql security definer set search_path='' as $$
declare x researchlens.documents;
begin
 select * into x from researchlens.documents where id=d;
 perform 1 from researchlens.profiles where user_id=x.owner_id for share;
 select * into x from researchlens.documents where id=d for update;
 if x.id is null or not (x.delete_requested_at is not null or (x.ingestion_status='pending_upload' and x.created_at<now()-interval '24 hours')) then raise exception 'Document is live'; end if;
end $$;
revoke all on function researchlens_private.lock_cleanup_document(uuid) from public,anon,authenticated,researchlens_api;
grant execute on function researchlens_private.lock_cleanup_document(uuid) to researchlens_worker;
create function researchlens_private.lock_avatar_cleanup(u uuid) returns jsonb language plpgsql security definer set search_path='' as $$
declare p researchlens.profiles;
begin select * into p from researchlens.profiles where user_id=u for share;
 if p.user_id is null then raise exception 'Profile unavailable'; end if;
 return to_jsonb(p);
end $$;
revoke all on function researchlens_private.lock_avatar_cleanup(uuid) from public,anon,authenticated,researchlens_api;
grant execute on function researchlens_private.lock_avatar_cleanup(uuid) to researchlens_worker;
