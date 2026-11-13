-- Forward-only Phase 2 correction. Review/apply in development before deployment.
-- No data deletion, no RLS widening, no new job-processing system.
create or replace function researchlens_private.retry_document(d uuid) returns void
language plpgsql security definer set search_path='' as $$
declare x researchlens.documents;
begin
 perform researchlens_private.lock_profile();
 perform pg_advisory_xact_lock(73482201);
 select * into x from researchlens.documents where id=d and owner_id=auth.uid()
   and delete_requested_at is null for update;
 if x.id is null then raise exception 'Document unavailable'; end if;
 if x.ingestion_status<>'failed' or x.source_uploaded_at is null then
   raise exception 'Invalid lifecycle transition';
 end if;
 if (select count(*) from researchlens.documents where owner_id=auth.uid() and ingestion_status in ('pending_upload','queued','processing'))>=2 or
    (select count(*) from researchlens.documents where ingestion_status in ('pending_upload','queued','processing'))>=8 then
   raise exception 'Ingestion queue quota exceeded';
 end if;
 update researchlens.documents set ingestion_status='queued',next_retry_at=null,last_error=null,
   lease_token=null,lease_expires_at=null,attempt_count=0,ingestion_task_id=gen_random_uuid(),
   progress_stage=1,progress_value=0,progress_stage_name='Queued'
 where id=d;
end $$;

create function researchlens_private.fail_upload(d uuid) returns void
language plpgsql security definer set search_path='' as $$
begin
 perform researchlens_private.lock_profile();
 -- A duplicate caller may have finished upload after the failed transaction.
 -- Only a still-pending upload may be tombstoned for durable worker cleanup.
 update researchlens.documents set ingestion_status='deleting',delete_requested_at=clock_timestamp(),
   lease_token=null,lease_expires_at=null,last_error='upload_admission_failed'
 where id=d and owner_id=auth.uid() and ingestion_status='pending_upload' and source_uploaded_at is null;
end $$;
revoke all on function researchlens_private.fail_upload(uuid) from public,anon,authenticated,researchlens_worker;
grant execute on function researchlens_private.fail_upload(uuid) to researchlens_api;

create or replace function researchlens_private.finish_upload(d uuid) returns void
language plpgsql security definer set search_path='' as $$
begin
 perform researchlens_private.lock_document_storage(d,null);
 update researchlens.documents set source_uploaded_at=clock_timestamp(),ingestion_status='queued',progress_stage_name='Queued'
 where id=d and owner_id=auth.uid() and ingestion_status='pending_upload' and delete_requested_at is null;
 if not found then raise exception 'Invalid lifecycle transition'; end if;
end $$;

create or replace function researchlens_private.claim_job() returns jsonb
language plpgsql security definer set search_path='' as $$
declare d researchlens.documents;
begin
 update researchlens.documents set ingestion_status='failed',lease_token=null,lease_expires_at=null,
   last_error='worker_final_attempt_expired'
 where ingestion_status='processing' and lease_expires_at<=now() and attempt_count>=3 and delete_requested_at is null;
 select x.* into d from researchlens.documents x join researchlens.profiles p on p.user_id=x.owner_id
 where p.is_active and p.deletion_requested_at is null and x.delete_requested_at is null and x.attempt_count<3 and
 ((x.ingestion_status='queued' and (x.next_retry_at is null or x.next_retry_at<=now())) or
  (x.ingestion_status='processing' and x.lease_expires_at<=now()))
 order by x.created_at for update of x skip locked limit 1;
 if not found then return null; end if;
 update researchlens.documents set ingestion_status='processing',lease_token=gen_random_uuid(),
   lease_expires_at=now()+interval '2 minutes',attempt_count=attempt_count+1,
   progress_stage=1,progress_value=0,progress_stage_name='Downloading PDF'
 where id=d.id returning * into d;
 return to_jsonb(d);
end $$;

create or replace function researchlens_private.job_progress(d uuid,l uuid,stage integer,value double precision,message text)
returns void language plpgsql security definer set search_path='' as $$
declare x researchlens.documents;
begin
 x=researchlens_private.assert_job(d,l);
 if stage not between 1 and 5 or stage<x.progress_stage or value<0 or value>1 or value::text='NaN' or message is null then
   raise exception 'Invalid lifecycle transition';
 end if;
 update researchlens.documents set lease_expires_at=now()+interval '2 minutes',progress_stage=stage,
   progress_value=value,progress_stage_name=left(message,120) where id=d and lease_token=l;
end $$;

create or replace function researchlens_private.job_fail(d uuid,l uuid) returns void
language plpgsql security definer set search_path='' as $$
begin
 perform researchlens_private.assert_job(d,l);
 update researchlens.documents set ingestion_status=case when attempt_count<3 then 'queued' else 'failed' end,
   next_retry_at=now()+interval '1 minute',last_error='analysis_failed',lease_token=null,lease_expires_at=null
 where id=d and lease_token=l and delete_requested_at is null;
end $$;

-- Evaluation content is user-owned research data; no automatic retention delete.
-- Stop new writes at conservative database headroom instead of deleting history.
create or replace function researchlens_private.save_evaluation(d uuid,r uuid,p jsonb) returns jsonb
language plpgsql security definer set search_path='' as $$
declare e researchlens.evaluation_runs;
begin
 perform researchlens_private.lock_profile();
 perform pg_advisory_xact_lock(73482201);
 if not researchlens_private.owns_revision(r) or not exists(select 1 from researchlens.documents where id=d and active_revision_id=r) then
   raise exception 'Document unavailable';
 end if;
 if octet_length(p::text)>1000000 or jsonb_array_length(p->'records')>50 then raise exception 'Evaluation size limit'; end if;
 if pg_database_size(current_database())+octet_length(p::text)*4>450000000 then raise exception 'Database quota exceeded'; end if;
 insert into researchlens.evaluation_runs(id,document_id,revision_id,query_text,query_signature,query_intent,origin,retrieval_config,records)
 values((p->>'run_id')::uuid,d,r,p->>'query_text',p->>'query_signature',p->>'query_intent',p->>'origin',p->'retrieval_config',p->'records')
 on conflict(document_id,query_signature) do nothing;
 select * into e from researchlens.evaluation_runs where document_id=d and query_signature=p->>'query_signature';
 return to_jsonb(e);
end $$;
