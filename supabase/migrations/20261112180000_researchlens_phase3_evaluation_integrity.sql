-- Phase 3: validate evaluation references at the same transaction boundary as persistence.
-- Preserves ownership, quotas and historical records. No data rewrite or deletion.
create or replace function researchlens_private.save_evaluation(d uuid,r uuid,p jsonb) returns jsonb
language plpgsql security definer set search_path='' as $$
declare e researchlens.evaluation_runs; a jsonb; ord bigint; c researchlens.document_chunks;
begin
 perform researchlens_private.lock_profile();
 perform pg_advisory_xact_lock(73482201);
 if not researchlens_private.owns_revision(r) or not exists(select 1 from researchlens.documents where id=d and active_revision_id=r) then
   raise exception 'Document unavailable';
 end if;
 if jsonb_typeof(p->'records') is distinct from 'array' or jsonb_array_length(p->'records') not between 1 and 50 or octet_length(p::text)>1000000 then
   raise exception 'Evaluation size limit';
 end if;
 if (select count(distinct x->>'record_id') from jsonb_array_elements(p->'records') x) <> jsonb_array_length(p->'records') or
    (select count(distinct x->>'chunk_id') from jsonb_array_elements(p->'records') x) <> jsonb_array_length(p->'records') then
   raise exception 'Duplicate evaluation identity';
 end if;
 if coalesce(p->>'expected_chunk_id','') <> '' and not exists(select 1 from researchlens.document_chunks where revision_id=r and chunk_id=p->>'expected_chunk_id') then
   raise exception 'Invalid expected chunk';
 end if;
 for a,ord in select value,ordinality from jsonb_array_elements(p->'records') with ordinality loop
   select * into c from researchlens.document_chunks where revision_id=r and chunk_id=a->>'chunk_id';
   if not found or a->>'document_id' is distinct from d::text or a->>'run_id' is distinct from p->>'run_id' or
      a->>'passage_text' is distinct from c.text or a->>'section_heading' is distinct from coalesce(c.section_heading,'') or
      a->>'page_numbers' is distinct from array_to_string(case when cardinality(c.page_numbers)>0 then c.page_numbers else array[c.page_no] end,', ') or
      jsonb_typeof(a->'rank') is distinct from 'number' or (a->>'rank')::integer is distinct from ord or
      coalesce(length(a->>'record_id'),0) not between 1 and 100 or
      a->>'revision_id' is distinct from r::text then raise exception 'Invalid evaluation reference'; end if;
   if a ? 'relevance_label' and (jsonb_typeof(a->'relevance_label') not in ('number','null') or
      a->>'relevance_label' is not null and a->>'relevance_label' not in ('0','1','2')) then raise exception 'Invalid label'; end if;
   if coalesce(a->>'expected_chunk_id','') <> '' and not exists(select 1 from researchlens.document_chunks where revision_id=r and chunk_id=a->>'expected_chunk_id') then
     raise exception 'Invalid expected chunk';
   end if;
 end loop;
 if pg_database_size(current_database())+octet_length(p::text)*4>450000000 then raise exception 'Database quota exceeded'; end if;
 insert into researchlens.evaluation_runs(id,document_id,revision_id,query_text,query_signature,query_intent,origin,retrieval_config,records)
 values((p->>'run_id')::uuid,d,r,p->>'query_text',p->>'query_signature',p->>'query_intent',p->>'origin',p->'retrieval_config',p->'records')
 on conflict(document_id,query_signature) do nothing;
 select * into e from researchlens.evaluation_runs where document_id=d and query_signature=p->>'query_signature';
 return to_jsonb(e);
end $$;
