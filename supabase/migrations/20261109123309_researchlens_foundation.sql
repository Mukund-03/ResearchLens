-- Fresh-start application foundation. No legacy data import or managed Auth writes.
create extension if not exists vector with schema extensions;
create schema if not exists researchlens;
create schema if not exists researchlens_private;
revoke all on schema researchlens, researchlens_private from public, anon, authenticated;

do $$ begin
  if not exists(select 1 from pg_roles where rolname='researchlens_api') then
    create role researchlens_api login noinherit nosuperuser nocreatedb nocreaterole nobypassrls;
  end if;
  if not exists(select 1 from pg_roles where rolname='researchlens_worker') then
    create role researchlens_worker login noinherit nosuperuser nocreatedb nocreaterole nobypassrls;
  end if;
  if exists(select 1 from pg_roles where rolname in ('researchlens_api','researchlens_worker') and (rolsuper or rolbypassrls or rolcreaterole)) then
    raise exception 'Unsafe pre-existing ResearchLens runtime role';
  end if;
end $$;
grant usage on schema researchlens, researchlens_private, extensions to researchlens_api, researchlens_worker;
grant usage on schema researchlens_private to authenticated;

create table researchlens.profiles (
  user_id uuid primary key references auth.users(id) on delete restrict,
  role text not null default 'USER' check(role in ('USER','ADMIN')),
  display_name text check(length(display_name)<=120),
  avatar_path text,
  is_active boolean not null default true,
  deletion_requested_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create table researchlens.documents (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references researchlens.profiles(user_id) on delete restrict,
  sha256 text not null check(sha256 ~ '^[0-9a-f]{64}$'),
  original_filename text not null check(length(original_filename) between 1 and 180),
  mime_type text not null default 'application/pdf' check(mime_type='application/pdf'),
  size_bytes bigint not null check(size_bytes between 1 and 50000000),
  source_bucket text not null default 'research-pdfs' check(source_bucket='research-pdfs'),
  source_key text not null unique,
  source_uploaded_at timestamptz,
  active_revision_id uuid,
  ingestion_status text not null default 'pending_upload' check(ingestion_status in ('pending_upload','queued','processing','ready','failed','deleting')),
  ingestion_task_id uuid not null default gen_random_uuid() unique,
  progress_stage smallint not null default 1 check(progress_stage between 1 and 5),
  progress_value double precision not null default 0 check(progress_value between 0 and 1),
  progress_stage_name text not null default 'Validate & Hash',
  progress_message text,
  last_error text,
  attempt_count integer not null default 0 check(attempt_count>=0),
  lease_token uuid,
  lease_expires_at timestamptz,
  next_retry_at timestamptz,
  asset_reserved_bytes bigint not null default 10000000 check(asset_reserved_bytes between 0 and 10000000),
  delete_requested_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique(owner_id,sha256),
  check(source_key=owner_id::text||'/'||id::text||'/source.pdf')
);
create index documents_library on researchlens.documents(owner_id,created_at desc,id);
create index documents_queue on researchlens.documents(ingestion_status,next_retry_at,created_at) where ingestion_status in ('queued','processing');
create index documents_cleanup on researchlens.documents(delete_requested_at) where delete_requested_at is not null;

create table researchlens.document_revisions (
  id uuid primary key default gen_random_uuid(),
  document_id uuid not null references researchlens.documents(id) on delete cascade,
  revision_no integer not null check(revision_no>0),
  state text not null default 'building' check(state in ('building','ready','failed')),
  parse_metadata jsonb not null default '{}', pages jsonb not null default '{}',
  full_markdown text not null default '', runtime_fingerprint jsonb not null default '{}',
  content_hash text check(content_hash ~ '^[0-9a-f]{64}$'),
  chunk_config jsonb not null default '{"max_tokens":500,"min_tokens":40,"overlap_tokens":40}',
  chunk_config_hash text,
  embedding_provider text not null default 'jina' check(embedding_provider='jina'),
  embedding_model text not null default 'jina-embeddings-v5-text-small' check(embedding_model='jina-embeddings-v5-text-small'),
  embedding_dimensions smallint not null default 1024 check(embedding_dimensions=1024),
  passage_task text not null default 'retrieval.passage' check(passage_task='retrieval.passage'),
  normalized boolean not null default true check(normalized),
  index_version text not null default 'v4_validated_index',
  index_key text, chunk_manifest_hash text, vector_checksum text,
  total_chunks integer not null default 0 check(total_chunks between 0 and 5000),
  created_at timestamptz not null default now(), completed_at timestamptz,
  unique(document_id,revision_no), unique(document_id,index_key), unique(document_id,id),
  check(state<>'ready' or (total_chunks>0 and content_hash is not null and index_key is not null and chunk_manifest_hash is not null and vector_checksum is not null and completed_at is not null))
);
alter table researchlens.documents add constraint documents_active_revision foreign key(id,active_revision_id)
  references researchlens.document_revisions(document_id,id) deferrable initially deferred;
create table researchlens.document_elements (
  revision_id uuid not null references researchlens.document_revisions(id) on delete cascade,
  element_id text not null check(element_id ~ '^[A-Za-z0-9_-]+$'), position integer not null check(position>=0),
  element_type text not null check(element_type in ('title','section_header','paragraph','table','picture','caption','formula','footnote','reference','list_item','code','page_header','page_footer','unknown')),
  raw_label text not null, text text not null default '', page_no integer check(page_no>0), level smallint,
  provenance jsonb not null default '[]', caption text, table_markdown text, table_data jsonb, metadata jsonb not null default '{}',
  asset_bucket text check(asset_bucket='research-assets'), asset_key text unique, asset_mime_type text,
  asset_sha256 text, asset_size_bytes bigint check(asset_size_bytes>0),
  primary key(revision_id,element_id), unique(revision_id,position),
  check((asset_key is null and asset_bucket is null and asset_size_bytes is null) or (asset_key is not null and asset_bucket is not null and asset_size_bytes is not null and asset_sha256 is not null and asset_mime_type is not null))
);
create index elements_type on researchlens.document_elements(revision_id,element_type,position);
create index elements_page on researchlens.document_elements(revision_id,page_no,position);
create table researchlens.document_chunks (
  revision_id uuid not null references researchlens.document_revisions(id) on delete cascade,
  chunk_id text not null, position integer not null check(position>=0), domain_document_id text not null,
  text text not null, page_no integer check(page_no>0), page_numbers integer[] not null default '{}',
  element_ids text[] not null default '{}', section_heading text, token_count integer check(token_count>=0), metadata jsonb not null default '{}',
  embedding_input_hash text not null, embedding extensions.vector(1024),
  primary key(revision_id,chunk_id), unique(revision_id,position),
  check(embedding is null or extensions.vector_norm(embedding)>0)
);
create table researchlens.evaluation_runs (
  id uuid primary key default gen_random_uuid(), document_id uuid not null, revision_id uuid not null,
  query_text text not null check(length(query_text) between 1 and 4000), query_signature text not null,
  query_intent text not null, origin text not null, retrieval_config jsonb not null default '{}', records jsonb not null default '[]',
  created_at timestamptz not null default now(), updated_at timestamptz not null default now(),
  unique(document_id,query_signature),
  foreign key(document_id,revision_id) references researchlens.document_revisions(document_id,id) on delete cascade,
  check(jsonb_typeof(records)='array' and jsonb_array_length(records)<=50)
);
create index evaluation_parent on researchlens.evaluation_runs(document_id,revision_id);
create index evaluation_history on researchlens.evaluation_runs(document_id,created_at desc,id);
create table researchlens.llm_usage_records (
  id uuid primary key default gen_random_uuid(), owner_id uuid references researchlens.profiles(user_id) on delete set null,
  document_id uuid references researchlens.documents(id) on delete set null,
  timestamp timestamptz not null default now(), provider text not null default 'groq', model text not null,
  prompt_tokens bigint not null check(prompt_tokens>=0), completion_tokens bigint not null check(completion_tokens>=0),
  total_tokens bigint not null check(total_tokens>=0), cached_tokens bigint not null check(cached_tokens between 0 and prompt_tokens),
  latency_ms double precision not null check(latency_ms between 0 and 86400000), success boolean not null,
  error_type text, cost_estimate_usd numeric(18,10) check(cost_estimate_usd>=0), cost_basis jsonb, usage_reported boolean,
  provider_request_id text, app_request_id uuid, attempt_no smallint not null default 1 check(attempt_no>0),
  unique(provider,provider_request_id), unique(app_request_id,attempt_no,provider)
);
create index usage_history on researchlens.llm_usage_records(provider,timestamp desc,id);
create index usage_model on researchlens.llm_usage_records(provider,model,timestamp);
create index usage_owner on researchlens.llm_usage_records(owner_id,timestamp);
create index usage_document on researchlens.llm_usage_records(document_id);

create function researchlens_private.touch() returns trigger language plpgsql set search_path='' as $$
begin new.updated_at=now(); return new; end $$;
create trigger profiles_touch before update on researchlens.profiles for each row execute function researchlens_private.touch();
create trigger documents_touch before update on researchlens.documents for each row execute function researchlens_private.touch();
create trigger evaluations_touch before update on researchlens.evaluation_runs for each row execute function researchlens_private.touch();
create function researchlens_private.new_profile() returns trigger language plpgsql security definer set search_path='' as $$
begin
  insert into researchlens.profiles(user_id,display_name) values(new.id,left(coalesce(new.raw_user_meta_data->>'full_name',new.raw_user_meta_data->>'name'),120));
  return new;
end $$;
create trigger researchlens_new_auth_user after insert on auth.users for each row execute function researchlens_private.new_profile();

create function researchlens_private.active_user() returns boolean language sql stable security definer set search_path='' as $$
 select exists(select 1 from researchlens.profiles where user_id=auth.uid() and is_active and deletion_requested_at is null)
$$;
create function researchlens_private.is_admin() returns boolean language sql stable security definer set search_path='' as $$
 select exists(select 1 from researchlens.profiles where user_id=auth.uid() and role='ADMIN' and is_active and deletion_requested_at is null)
$$;
create function researchlens_private.owns_document(d uuid) returns boolean language sql stable security definer set search_path='' as $$
 select researchlens_private.active_user() and exists(select 1 from researchlens.documents where id=d and owner_id=auth.uid() and delete_requested_at is null)
$$;
create function researchlens_private.owns_revision(r uuid) returns boolean language sql stable security definer set search_path='' as $$
 select exists(select 1 from researchlens.document_revisions x where x.id=r and x.state='ready' and researchlens_private.owns_document(x.document_id))
$$;
alter table researchlens.profiles enable row level security;
alter table researchlens.documents enable row level security;
alter table researchlens.document_revisions enable row level security;
alter table researchlens.document_elements enable row level security;
alter table researchlens.document_chunks enable row level security;
alter table researchlens.evaluation_runs enable row level security;
alter table researchlens.llm_usage_records enable row level security;
create policy profiles_self on researchlens.profiles for select to researchlens_api using(user_id=auth.uid());
create policy documents_owner on researchlens.documents for select to researchlens_api using(researchlens_private.owns_document(id));
create policy revisions_owner on researchlens.document_revisions for select to researchlens_api using(state='ready' and researchlens_private.owns_document(document_id));
create policy elements_owner on researchlens.document_elements for select to researchlens_api using(researchlens_private.owns_revision(revision_id));
create policy chunks_owner on researchlens.document_chunks for select to researchlens_api using(researchlens_private.owns_revision(revision_id));
create policy evaluations_owner on researchlens.evaluation_runs for select to researchlens_api using(researchlens_private.owns_document(document_id));
create policy usage_admin on researchlens.llm_usage_records for select to researchlens_api using(researchlens_private.is_admin());
grant select on all tables in schema researchlens to researchlens_api;

-- All client-facing writes derive the identity from verified transaction context.
create function researchlens_private.edit_profile(n text,a text) returns jsonb language plpgsql security definer set search_path='' as $$
declare p researchlens.profiles;
begin
 if not researchlens_private.active_user() then raise exception 'Account unavailable'; end if;
 if a is not null and a !~ ('^'||auth.uid()::text||'/[0-9a-f-]+\.png$') then raise exception 'Invalid avatar path'; end if;
 update researchlens.profiles set display_name=n,avatar_path=a where user_id=auth.uid() and is_active returning * into p;
 return to_jsonb(p);
end $$;
create function researchlens_private.lock_profile() returns jsonb language plpgsql security definer set search_path='' as $$
declare p researchlens.profiles;
begin select * into p from researchlens.profiles where user_id=auth.uid() for update;
 if not p.is_active or p.deletion_requested_at is not null or p.user_id is null then raise exception 'Account unavailable'; end if;
 return to_jsonb(p); end $$;

create function researchlens_private.accept_document(h text,n text,s bigint) returns jsonb language plpgsql security definer set search_path='' as $$
declare d researchlens.documents; v uuid=gen_random_uuid(); used bigint;
begin
 perform researchlens_private.lock_profile();
 perform pg_advisory_xact_lock(73482201);
 select * into d from researchlens.documents where owner_id=auth.uid() and sha256=h;
 if found then return to_jsonb(d); end if;
 select coalesce(sum(size_bytes+asset_reserved_bytes),0) into used from researchlens.documents where owner_id=auth.uid();
 used=used+coalesce((select sum(e.asset_size_bytes) from researchlens.document_elements e join researchlens.document_revisions r on r.id=e.revision_id join researchlens.documents x on x.id=r.document_id where x.owner_id=auth.uid()),0);
 if used+s+10000000>100000000 then raise exception 'User storage quota exceeded'; end if;
 if (select coalesce(sum(size_bytes+asset_reserved_bytes),0) from researchlens.documents)+s+10000000+
    coalesce((select sum(asset_size_bytes) from researchlens.document_elements),0)>900000000 then raise exception 'Application storage quota exceeded'; end if;
 insert into researchlens.documents(id,owner_id,sha256,original_filename,size_bytes,source_key)
 values(v,auth.uid(),h,n,s,auth.uid()::text||'/'||v::text||'/source.pdf') returning * into d;
 return to_jsonb(d);
end $$;
create function researchlens_private.finish_upload(d uuid) returns void language plpgsql security definer set search_path='' as $$
begin
 if not researchlens_private.owns_document(d) then raise exception 'Document unavailable'; end if;
 update researchlens.documents set source_uploaded_at=now(),ingestion_status='queued' where id=d and owner_id=auth.uid() and ingestion_status='pending_upload';
end $$;
create function researchlens_private.retry_document(d uuid) returns void language plpgsql security definer set search_path='' as $$
begin
 if not researchlens_private.owns_document(d) then raise exception 'Document unavailable'; end if;
 update researchlens.documents set ingestion_status='queued',next_retry_at=null,last_error=null,lease_token=null,lease_expires_at=null,attempt_count=0,ingestion_task_id=gen_random_uuid()
 where id=d and owner_id=auth.uid() and ingestion_status='failed' and source_uploaded_at is not null;
end $$;
create function researchlens_private.delete_document(d uuid) returns void language plpgsql security definer set search_path='' as $$
begin
 perform researchlens_private.lock_profile();
 if not researchlens_private.owns_document(d) then raise exception 'Document unavailable'; end if;
 update researchlens.documents set delete_requested_at=now(),ingestion_status='deleting',lease_token=null where id=d and owner_id=auth.uid();
end $$;
create function researchlens_private.delete_account() returns void language plpgsql security definer set search_path='' as $$
begin
 perform researchlens_private.lock_profile();
 update researchlens.profiles set is_active=false,deletion_requested_at=now() where user_id=auth.uid();
 update researchlens.documents set delete_requested_at=now(),ingestion_status='deleting',lease_token=null where owner_id=auth.uid();
end $$;

-- Worker can execute only narrowly scoped operations; no table SELECT/CRUD grants.
create function researchlens_private.assert_job(d uuid,l uuid) returns researchlens.documents language plpgsql security definer set search_path='' as $$
declare x researchlens.documents;
begin
 select * into x from researchlens.documents where id=d and lease_token=l and ingestion_status='processing' and delete_requested_at is null and lease_expires_at>now();
 if x.id is null or not exists(select 1 from researchlens.profiles where user_id=x.owner_id and is_active and deletion_requested_at is null) then raise exception 'Job lease lost'; end if;
 return x;
end $$;
create function researchlens_private.claim_job() returns jsonb language plpgsql security definer set search_path='' as $$
declare d researchlens.documents;
begin
 select x.* into d from researchlens.documents x join researchlens.profiles p on p.user_id=x.owner_id
 where p.is_active and p.deletion_requested_at is null and x.delete_requested_at is null and x.attempt_count<3 and
 ((x.ingestion_status='queued' and (x.next_retry_at is null or x.next_retry_at<=now())) or (x.ingestion_status='processing' and x.lease_expires_at<=now()))
 order by x.created_at for update of x skip locked limit 1;
 if not found then return null; end if;
 update researchlens.documents set ingestion_status='processing',lease_token=gen_random_uuid(),lease_expires_at=now()+interval '2 minutes',attempt_count=attempt_count+1 where id=d.id returning * into d;
 return to_jsonb(d);
end $$;
create function researchlens_private.job_progress(d uuid,l uuid,stage integer,value double precision,message text) returns void language plpgsql security definer set search_path='' as $$
begin perform researchlens_private.assert_job(d,l);
 update researchlens.documents set lease_expires_at=now()+interval '2 minutes',progress_stage=stage,progress_value=value,progress_stage_name=left(message,120) where id=d and lease_token=l; end $$;
create function researchlens_private.job_snapshot(d uuid,l uuid) returns jsonb language plpgsql security definer set search_path='' as $$
declare r researchlens.document_revisions;
begin perform researchlens_private.assert_job(d,l);
 select * into r from researchlens.document_revisions where document_id=d and state='building' order by revision_no desc limit 1;
 if r.id is null then return null; end if;
 return jsonb_build_object('revision',to_jsonb(r),'elements',coalesce((select jsonb_agg(to_jsonb(e) order by e.position) from researchlens.document_elements e where e.revision_id=r.id),'[]'::jsonb),
 'chunks',coalesce((select jsonb_agg(to_jsonb(c)||jsonb_build_object('embedding',c.embedding::text) order by c.position) from researchlens.document_chunks c where c.revision_id=r.id),'[]'::jsonb));
end $$;
create function researchlens_private.job_parse(d uuid,l uuid,p jsonb) returns uuid language plpgsql security definer set search_path='' as $$
declare r uuid; x jsonb; owner uuid;
begin
 owner=(researchlens_private.assert_job(d,l)).owner_id;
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
create function researchlens_private.job_vectors(d uuid,l uuid,r uuid,v jsonb) returns void language plpgsql security definer set search_path='' as $$
declare x jsonb;
begin
 perform researchlens_private.assert_job(d,l);
 if not exists(select 1 from researchlens.document_revisions where id=r and document_id=d and state='building') then raise exception 'Invalid revision'; end if;
 if jsonb_array_length(v)>50 then raise exception 'Embedding batch limit'; end if;
 for x in select value from jsonb_array_elements(v) loop
  update researchlens.document_chunks set embedding=(x->>'vector')::extensions.vector(1024) where revision_id=r and chunk_id=x->>'chunk_id' and embedding is null;
  if not found then raise exception 'Unexpected vector checkpoint'; end if;
 end loop;
end $$;
create function researchlens_private.job_publish(d uuid,l uuid,r uuid,m text,v text) returns void language plpgsql security definer set search_path='' as $$
declare n integer;
begin
 perform researchlens_private.assert_job(d,l);
 select total_chunks into n from researchlens.document_revisions where id=r and document_id=d and state='building';
 if n is null or n<1 or (select count(*) from researchlens.document_chunks where revision_id=r and embedding is not null)<>n or
 (select min(position) from researchlens.document_chunks where revision_id=r)<>0 or (select max(position) from researchlens.document_chunks where revision_id=r)<>n-1 or
 exists(select 1 from researchlens.document_chunks c cross join lateral unnest(c.element_ids) a where c.revision_id=r and not exists(select 1 from researchlens.document_elements e where e.revision_id=r and e.element_id=a)) then raise exception 'Incomplete index'; end if;
 if m !~ '^[0-9a-f]{64}$' or v !~ '^[0-9a-f]{64}$' then raise exception 'Invalid manifest'; end if;
 update researchlens.document_revisions set state='ready',completed_at=now(),chunk_manifest_hash=m,vector_checksum=v where id=r;
 update researchlens.documents set active_revision_id=r,ingestion_status='ready',progress_value=1,progress_stage=5,progress_stage_name='Ready',asset_reserved_bytes=0,lease_token=null,lease_expires_at=null,last_error=null where id=d;
end $$;
create function researchlens_private.job_fail(d uuid,l uuid) returns void language plpgsql security definer set search_path='' as $$
begin
 update researchlens.documents set ingestion_status=case when attempt_count<3 then 'queued' else 'failed' end,next_retry_at=now()+interval '1 minute',last_error='Analysis failed. Retry or contact the operator.',lease_token=null,lease_expires_at=null where id=d and lease_token=l and delete_requested_at is null;
end $$;
create function researchlens_private.lock_document_storage(d uuid,l uuid default null) returns jsonb language plpgsql security definer set search_path='' as $$
declare x researchlens.documents;
begin
 select * into x from researchlens.documents where id=d;
 perform 1 from researchlens.profiles where user_id=x.owner_id and is_active and deletion_requested_at is null for share;
 if not found then raise exception 'Account unavailable'; end if;
 select * into x from researchlens.documents where id=d for update;
 if l is null then
  if not researchlens_private.owns_document(d) then raise exception 'Document unavailable'; end if;
 else perform researchlens_private.assert_job(d,l); end if;
 return to_jsonb(x);
end $$;

create function researchlens_private.save_evaluation(d uuid,r uuid,p jsonb) returns jsonb language plpgsql security definer set search_path='' as $$
declare e researchlens.evaluation_runs;
begin
 perform researchlens_private.lock_profile();
 if not researchlens_private.owns_revision(r) or not exists(select 1 from researchlens.documents where id=d and active_revision_id=r) then raise exception 'Document unavailable'; end if;
 if octet_length(p::text)>1000000 or jsonb_array_length(p->'records')>50 then raise exception 'Evaluation size limit'; end if;
 insert into researchlens.evaluation_runs(id,document_id,revision_id,query_text,query_signature,query_intent,origin,retrieval_config,records)
 values((p->>'run_id')::uuid,d,r,p->>'query_text',p->>'query_signature',p->>'query_intent',p->>'origin',p->'retrieval_config',p->'records')
 on conflict(document_id,query_signature) do nothing;
 select * into e from researchlens.evaluation_runs where document_id=d and query_signature=p->>'query_signature'; return to_jsonb(e);
end $$;
create function researchlens_private.label_evaluation(k text,n integer) returns boolean language plpgsql security definer set search_path='' as $$
declare e researchlens.evaluation_runs;
begin
 if n is not null and n not in (0,1,2) then raise exception 'Invalid label'; end if;
 select * into e from researchlens.evaluation_runs x where researchlens_private.owns_document(x.document_id) and exists(select 1 from jsonb_array_elements(x.records) a where a->>'record_id'=k) for update;
 if not found then return false; end if;
 update researchlens.evaluation_runs set records=(select jsonb_agg(case when a->>'record_id'=k then jsonb_set(a,'{relevance_label}',coalesce(to_jsonb(n),'null'::jsonb)) else a end order by ord) from jsonb_array_elements(e.records) with ordinality q(a,ord)) where id=e.id; return true;
end $$;
create function researchlens_private.record_usage(d uuid,p jsonb) returns void language plpgsql security definer set search_path='' as $$
begin
 if not researchlens_private.active_user() or (d is not null and not researchlens_private.owns_document(d)) then return; end if;
 insert into researchlens.llm_usage_records(id,owner_id,document_id,timestamp,model,prompt_tokens,completion_tokens,total_tokens,cached_tokens,latency_ms,success,error_type,cost_estimate_usd)
 values((p->>'id')::uuid,auth.uid(),d,(p->>'timestamp')::timestamptz,p->>'model',(p->>'prompt_tokens')::bigint,(p->>'completion_tokens')::bigint,(p->>'total_tokens')::bigint,(p->>'cached_tokens')::bigint,(p->>'latency_ms')::float8,(p->>'success')::boolean,p->>'error_type',(p->>'cost_estimate_usd')::numeric) on conflict do nothing;
end $$;

create function researchlens_private.cleanup_candidates() returns jsonb language sql security definer set search_path='' as $$
 select jsonb_build_object('documents',coalesce((select jsonb_agg(to_jsonb(d)) from researchlens.documents d where d.delete_requested_at is not null or (d.ingestion_status='pending_upload' and d.created_at<now()-interval '24 hours')),'[]'::jsonb),
 'accounts',coalesce((select jsonb_agg(to_jsonb(p)) from researchlens.profiles p where p.deletion_requested_at is not null),'[]'::jsonb))
$$;
create function researchlens_private.cleanup_document(d uuid) returns void language plpgsql security definer set search_path='' as $$
begin
 if not exists(select 1 from researchlens.documents where id=d and (delete_requested_at is not null or (ingestion_status='pending_upload' and created_at<now()-interval '24 hours'))) then raise exception 'Document is live'; end if;
 delete from researchlens.llm_usage_records where document_id=d;
 delete from researchlens.documents where id=d;
end $$;
create function researchlens_private.cleanup_account(u uuid) returns void language plpgsql security definer set search_path='' as $$
begin
 if not exists(select 1 from researchlens.profiles where user_id=u and deletion_requested_at is not null) or exists(select 1 from researchlens.documents where owner_id=u) then raise exception 'Account cleanup incomplete'; end if;
 delete from researchlens.llm_usage_records where owner_id=u;
 delete from researchlens.profiles where user_id=u;
end $$;

revoke all on all functions in schema researchlens_private from public,anon,authenticated,researchlens_api,researchlens_worker;
grant execute on function researchlens_private.active_user(),researchlens_private.is_admin(),researchlens_private.owns_document(uuid),researchlens_private.owns_revision(uuid),researchlens_private.lock_profile(),researchlens_private.edit_profile(text,text),researchlens_private.accept_document(text,text,bigint),researchlens_private.finish_upload(uuid),researchlens_private.retry_document(uuid),researchlens_private.delete_document(uuid),researchlens_private.delete_account(),researchlens_private.lock_document_storage(uuid,uuid),researchlens_private.save_evaluation(uuid,uuid,jsonb),researchlens_private.label_evaluation(text,integer),researchlens_private.record_usage(uuid,jsonb) to researchlens_api;
grant execute on function researchlens_private.claim_job(),researchlens_private.job_progress(uuid,uuid,integer,double precision,text),researchlens_private.job_snapshot(uuid,uuid),researchlens_private.job_parse(uuid,uuid,jsonb),researchlens_private.job_vectors(uuid,uuid,uuid,jsonb),researchlens_private.job_publish(uuid,uuid,uuid,text,text),researchlens_private.job_fail(uuid,uuid),researchlens_private.lock_document_storage(uuid,uuid),researchlens_private.cleanup_candidates(),researchlens_private.cleanup_document(uuid),researchlens_private.cleanup_account(uuid) to researchlens_worker;
alter default privileges in schema researchlens revoke all on tables from public,anon,authenticated;
alter default privileges in schema researchlens_private revoke execute on functions from public;

