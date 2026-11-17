-- Read-only operational aggregates. No RLS policies or paper access are widened.
-- Apply through the existing operator migration process after explicit approval.
create function researchlens_private.admin_operations() returns jsonb
language plpgsql security definer set search_path='' as $$
begin
 if not researchlens_private.is_admin() then raise exception 'ADMIN access required'; end if;
 return jsonb_build_object(
  'counts',(select coalesce(jsonb_object_agg(ingestion_status,n),'{}'::jsonb)
    from (select ingestion_status,count(*) n from researchlens.documents group by ingestion_status) s),
  'active_leases',(select count(*) from researchlens.documents where ingestion_status='processing' and lease_expires_at>now()),
  'expired_leases',(select count(*) from researchlens.documents where ingestion_status='processing' and lease_expires_at<=now()),
  'last_worker_activity',(select max(updated_at) from researchlens.documents where ingestion_status='processing'),
  'latest_ready',(select max(updated_at) from researchlens.documents where ingestion_status='ready'),
  'recent_jobs',(select coalesce(jsonb_agg(to_jsonb(s)),'[]'::jsonb) from
    (select id,ingestion_status,progress_stage,attempt_count,updated_at,
      case when last_error is not null then 'analysis_failed' end as error_category
     from researchlens.documents where ingestion_status in ('processing','queued','failed')
     order by updated_at desc limit 20) s));
end $$;
revoke all on function researchlens_private.admin_operations() from public,anon,authenticated,researchlens_worker;
grant execute on function researchlens_private.admin_operations() to researchlens_api;
