"""Export <=6 active READY revisions through read-only, owner-scoped transactions.

Operator-only utility. Existing Supabase Auth admin credentials discover verified
account identifiers; the restricted API login still enforces document RLS. No
sessions are minted, no worker RPCs are called, and no records are written.
"""
from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path
from typing import Any

from common import BASE, ROOT, file_hash, load_validated_snapshot, utc_now, write_new
import httpx
from dotenv import load_dotenv
from psycopg import connect
from src.cloud.database import connection_options


def verified_owners() -> tuple[list[str], int]:
    owners: list[str] = []
    calls = 0
    with httpx.Client(timeout=15, trust_env=False, follow_redirects=False) as client:
        for page in range(1, 11):
            response = client.get(
                os.environ["SUPABASE_URL"].rstrip("/") + "/auth/v1/admin/users",
                headers={"apikey": os.environ["SUPABASE_SECRET_KEY"],
                         "Authorization": "Bearer " + os.environ["SUPABASE_SECRET_KEY"]},
                params={"page": page, "per_page": 100},
            )
            calls += 1
            response.raise_for_status()
            users = response.json()["users"]
            owners.extend(u["id"] for u in users if u.get("email_confirmed_at") or u.get("confirmed_at"))
            if len(users) < 100:
                break
        else:
            raise ValueError("Owner discovery exceeded bounded pagination")
    return list(dict.fromkeys(owners)), calls


def configure_identity(conn: Any, owner: str) -> None:
    conn.execute(
        "select set_config('request.jwt.claims',%s,true),"
        "set_config('statement_timeout','15000',true),set_config('lock_timeout','5000',true)",
        (json.dumps({"sub": owner, "role": "authenticated"}),),
    )
    info = conn.execute(
        "select current_user as name,session_user as login,rolsuper,rolbypassrls,"
        "rolcreaterole,rolcreatedb,"
        "exists(select 1 from pg_namespace where nspname in ('researchlens','researchlens_private') "
        "and nspowner=pg_roles.oid) as owns_schema,"
        "exists(select 1 from pg_class c join pg_namespace n on n.oid=c.relnamespace "
        "where n.nspname='researchlens' and c.relowner=pg_roles.oid) as owns_tables "
        "from pg_roles where rolname=current_user"
    ).fetchone()
    if (not info or info["name"] != "researchlens_api" or info["login"] != "researchlens_api"
            or any(info[k] for k in ("rolsuper", "rolbypassrls", "rolcreaterole", "rolcreatedb", "owns_schema", "owns_tables"))):
        raise ValueError("Unsafe database login")
    if conn.execute("show transaction_read_only").fetchone()["transaction_read_only"] != "on":
        raise ValueError("Export transaction must be read only")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-documents", type=int, default=6, choices=range(1, 7))
    args = parser.parse_args()
    if (BASE / "corpus_manifest.json").exists() or (BASE / "snapshots").exists():
        raise FileExistsError("Frozen corpus already exists; do not overwrite it")
    load_dotenv(ROOT / ".env", override=False, encoding="utf-8-sig")
    owners, auth_calls = verified_owners()
    documents: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []
    sql_calls = 0
    transactions = 0
    started = time.perf_counter()
    with connect(os.environ["DATABASE_URL"], **connection_options(os.environ["DATABASE_URL"])) as conn:
        conn.read_only = True
        for owner in owners:
            with conn.transaction():
                transactions += 1
                configure_identity(conn, owner)
                rows = conn.execute(
                    "select d.id from researchlens.documents d join researchlens.document_revisions r "
                    "on r.id=d.active_revision_id and r.document_id=d.id "
                    "where d.ingestion_status='ready' and d.delete_requested_at is null and r.state='ready' "
                    "order by d.created_at desc,d.id limit 6"
                ).fetchall()
                sql_calls += 4
            for row in rows:
                if len(documents) >= args.max_documents:
                    break
                begin = time.perf_counter()
                with conn.transaction():
                    transactions += 1
                    configure_identity(conn, owner)
                    doc = conn.execute(
                        "select * from researchlens.documents where id=%s and ingestion_status='ready' "
                        "and delete_requested_at is null", (row["id"],),
                    ).fetchone()
                    if not doc:
                        continue
                    rev = conn.execute(
                        "select * from researchlens.document_revisions where id=%s and document_id=%s "
                        "and state='ready'", (doc["active_revision_id"], doc["id"]),
                    ).fetchone()
                    if not rev:
                        continue
                    elements = conn.execute(
                        "select * from researchlens.document_elements where revision_id=%s order by position",
                        (rev["id"],),
                    ).fetchall()
                    chunks = conn.execute(
                        "select *,embedding::text as embedding from researchlens.document_chunks "
                        "where revision_id=%s order by position", (rev["id"],),
                    ).fetchall()
                    sql_calls += 7
                data = {"document": doc, "revision": rev, "elements": elements, "chunks": chunks}
                path = BASE / "snapshots" / (str(doc["id"]) + ".json")
                # Validate the JSON representation in memory before saving it.
                from src.cloud.codec import decode_document, decode_index
                from src.chunker import chunker_for_revision
                parsed = decode_document(rev, elements)
                decoded_chunks, _, _ = decode_index(rev, chunks)
                if [c.to_dict() for c in decoded_chunks] != [c.to_dict() for c in chunker_for_revision(rev).chunk(parsed)]:
                    raise ValueError("Persisted chunk parity mismatch")
                write_new(path, data)
                load_validated_snapshot(path)
                documents.append({
                    "document_id": str(doc["id"]), "owner_id": owner,
                    "revision_id": str(rev["id"]), "revision_no": rev["revision_no"],
                    "filename": doc["original_filename"], "pages": parsed.metadata.num_pages,
                    "total_chunks": len(chunks), "snapshot": path.relative_to(BASE).as_posix(),
                    "snapshot_sha256": file_hash(path), "content_hash": rev["content_hash"],
                    "index_key": rev["index_key"], "index_version": rev["index_version"],
                    "chunk_manifest_hash": rev["chunk_manifest_hash"], "vector_checksum": rev["vector_checksum"],
                    "chunk_config_hash": rev["chunk_config_hash"], "runtime_fingerprint": rev["runtime_fingerprint"],
                    "load_and_validation_ms": round((time.perf_counter()-begin)*1000, 3),
                })
                print(json.dumps({"exported": doc["original_filename"], "chunks": len(chunks)}), flush=True)
    if not documents:
        raise ValueError("No validated active READY documents available")
    write_new(BASE / "corpus_manifest.json", {
        "schema_version": 1, "exported_at": utc_now(), "documents": documents,
        "access": "operator Auth-admin GET discovery + restricted owner-scoped READ ONLY SQL; RLS remains enabled",
        "auth_admin_get_requests": auth_calls, "sql_statements": sql_calls,
        "read_only_transactions": transactions, "load_wall_seconds": round(time.perf_counter()-started, 3),
        "validation_failures": failures,
    })


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(json.dumps({"failed": type(error).__name__, "sqlstate": getattr(error, "sqlstate", None),
                          "http_status": getattr(getattr(error, "response", None), "status_code", None)}))
        raise SystemExit(1) from None
