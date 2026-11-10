-- Conservative admission headroom for Supabase Free; no retrieval threshold changes.
create or replace function researchlens_private.accept_document(h text,n text,s bigint) returns jsonb language plpgsql security definer set search_path='' as $$
declare d researchlens.documents; v uuid=gen_random_uuid(); used bigint;
begin
 perform researchlens_private.lock_profile();
 perform pg_advisory_xact_lock(73482201);
 select * into d from researchlens.documents where owner_id=auth.uid() and sha256=h;
 if found then return to_jsonb(d); end if;
 if (select count(*) from researchlens.documents where owner_id=auth.uid() and ingestion_status in ('pending_upload','queued','processing'))>=2 or
    (select count(*) from researchlens.documents where ingestion_status in ('pending_upload','queued','processing'))>=8 then raise exception 'Ingestion queue quota exceeded'; end if;
 if pg_database_size(current_database())>400000000 then raise exception 'Database quota exceeded'; end if;
 select coalesce(sum(size_bytes+asset_reserved_bytes),0) into used from researchlens.documents where owner_id=auth.uid();
 used=used+coalesce((select sum(e.asset_size_bytes) from researchlens.document_elements e join researchlens.document_revisions r on r.id=e.revision_id join researchlens.documents x on x.id=r.document_id where x.owner_id=auth.uid()),0);
 if used+s+10000000>100000000 then raise exception 'User storage quota exceeded'; end if;
 if (select coalesce(sum(size_bytes+asset_reserved_bytes),0) from researchlens.documents)+s+10000000+
    coalesce((select sum(asset_size_bytes) from researchlens.document_elements),0)>900000000 then raise exception 'Application storage quota exceeded'; end if;
 insert into researchlens.documents(id,owner_id,sha256,original_filename,size_bytes,source_key)
 values(v,auth.uid(),h,n,s,auth.uid()::text||'/'||v::text||'/source.pdf') returning * into d;
 return to_jsonb(d);
end $$;
create or replace function researchlens_private.job_parse(d uuid,l uuid,p jsonb) returns uuid language plpgsql security definer set search_path='' as $$
declare r uuid; x jsonb; owner uuid;
begin
 owner=(researchlens_private.assert_job(d,l)).owner_id;
 if pg_database_size(current_database())+octet_length(p::text)*4+jsonb_array_length(p->'chunks')*8192>450000000 then raise exception 'Database quota exceeded'; end if;
 if octet_length(p::text)>64000000 or jsonb_array_length(p->'elements')>50000 or jsonb_array_length(p->'chunks') not between 1 and 5000 then raise exception 'Artifact size limit'; end if;
 select id into r from researchlens.document_revisions where document_id=d and state='building' limit 1;
 if r is not null then raise exception 'Existing building revision must be resumed'; end if;
 r=(p->>'id')::uuid;
 insert into researchlens.document_revisions(id,document_id,revision_no,parse_metadata,pages,full_markdown,runtime_fingerprint,content_hash,chunk_config_hash,index_key,total_chunks)
 values(r,d,1,p->'parse_metadata',p->'pages',p->>'full_markdown',p->'runtime_fingerprint',p->>'content_hash',p->>'chunk_config_hash',p->>'index_key',jsonb_array_length(p->'chunks'));
 for x in select value from jsonb_array_elements(p->'elements') loop
  if x->>'asset_key' is not null and x->>'asset_key'<>owner::text||'/'||d::text||'/'||r::text||'/'||(x->>'element_id')||'.png' then raise exception 'Invalid asset scope'; end if;
  insert into researchlens.document_elements(revision_id,element_id,position,element_type,raw_label,text,page_no,level,provenance,caption,table_markdown,table_data,metadata,asset_bucket,asset_key,asset_mime_type,asset_sha256,asset_size_bytes)
  values(r,x->>'element_id',(x->>'position')::int,x->>'element_type',x->>'raw_label',x->>'text',(x->>'page_no')::int,(x->>'level')::smallint,x->'provenance',x->>'caption',x->>'table_markdown',x->'table_data',x->'metadata',x->>'asset_bucket',x->>'asset_key',x->>'asset_mime_type',x->>'asset_sha256',(x->>'asset_size_bytes')::bigint);
 end loop;
 if (select coalesce(sum(asset_size_bytes),0) from researchlens.document_elements where revision_id=r)>10000000 then raise exception 'Asset budget exceeded'; end if;
 for x in select value from jsonb_array_elements(p->'chunks') loop
  insert into researchlens.document_chunks(revision_id,chunk_id,position,domain_document_id,text,page_no,page_numbers,element_ids,section_heading,token_count,metadata,embedding_input_hash)
  values(r,x->>'chunk_id',(x->>'position')::int,x->>'document_id',x->>'text',(x->>'page_no')::int,ARRAY(select jsonb_array_elements_text(x->'page_numbers')::int),ARRAY(select jsonb_array_elements_text(x->'element_ids')),x->>'section_heading',(x->>'token_count')::int,x->'metadata',x->>'embedding_input_hash');
 end loop;
 return r;
end $$;
