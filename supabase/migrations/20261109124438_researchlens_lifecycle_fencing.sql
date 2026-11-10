-- Lease fencing, retry recovery and durable account cleanup.
create or replace function researchlens_private.assert_job(d uuid,l uuid) returns researchlens.documents language plpgsql security definer set search_path='' as $$
declare x researchlens.documents;
begin
 select * into x from researchlens.documents where id=d;
 perform 1 from researchlens.profiles where user_id=x.owner_id and is_active and deletion_requested_at is null for share;
 if not found then raise exception 'Job lease lost'; end if;
 select * into x from researchlens.documents where id=d and lease_token=l and ingestion_status='processing' and delete_requested_at is null and lease_expires_at>now() for update;
 if x.id is null then raise exception 'Job lease lost'; end if;
 return x;
end $$;
create or replace function researchlens_private.claim_job() returns jsonb language plpgsql security definer set search_path='' as $$
declare d researchlens.documents;
begin
 update researchlens.documents set ingestion_status='failed',lease_token=null,lease_expires_at=null,last_error='Worker stopped during final attempt. Retry analysis.'
 where ingestion_status='processing' and lease_expires_at<=now() and attempt_count>=3 and delete_requested_at is null;
 select x.* into d from researchlens.documents x join researchlens.profiles p on p.user_id=x.owner_id
 where p.is_active and p.deletion_requested_at is null and x.delete_requested_at is null and x.attempt_count<3 and
 ((x.ingestion_status='queued' and (x.next_retry_at is null or x.next_retry_at<=now())) or (x.ingestion_status='processing' and x.lease_expires_at<=now()))
 order by x.created_at for update of x skip locked limit 1;
 if not found then return null; end if;
 update researchlens.documents set ingestion_status='processing',lease_token=gen_random_uuid(),lease_expires_at=now()+interval '2 minutes',attempt_count=attempt_count+1 where id=d.id returning * into d;
 return to_jsonb(d);
end $$;
-- Retain the deletion marker until native Auth deletion succeeds. The FK cascades
-- only after cleanup_account verifies that no application documents remain.
alter table researchlens.profiles drop constraint profiles_user_id_fkey;
alter table researchlens.profiles add constraint profiles_user_id_fkey foreign key(user_id) references auth.users(id) on delete cascade;
create or replace function researchlens_private.cleanup_account(u uuid) returns void language plpgsql security definer set search_path='' as $$
begin
 perform 1 from researchlens.profiles where user_id=u and deletion_requested_at is not null for update;
 if not found or exists(select 1 from researchlens.documents where owner_id=u) then raise exception 'Account cleanup incomplete'; end if;
 delete from researchlens.llm_usage_records where owner_id=u;
 -- The worker next calls native Auth DELETE. On failure this row remains retryable.
end $$;
create function researchlens_private.avatar_cleanup_candidates() returns jsonb language sql security definer set search_path='' as $$
 select coalesce(jsonb_agg(jsonb_build_object('user_id',user_id,'avatar_path',avatar_path,'deleting',deletion_requested_at is not null)),'[]'::jsonb) from researchlens.profiles
$$;
grant execute on function researchlens_private.avatar_cleanup_candidates() to researchlens_worker;
revoke all on function researchlens_private.avatar_cleanup_candidates() from public,anon,authenticated,researchlens_api;
create function researchlens_private.retention_cleanup() returns void language sql security definer set search_path='' as $$
 delete from researchlens.llm_usage_records where timestamp<now()-interval '90 days'
$$;
revoke all on function researchlens_private.retention_cleanup() from public,anon,authenticated,researchlens_api;
grant execute on function researchlens_private.retention_cleanup() to researchlens_worker;
