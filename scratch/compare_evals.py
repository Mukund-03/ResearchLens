import csv

with open("scratch/evaluation_after_chunking_fix.csv", encoding="utf-8") as f:
    rows = list(csv.DictReader(f))

print(f"Total rows in new evaluation CSV: {len(rows)}")
for r in rows:
    q = r["query_text"][:40]
    rank = r["rank"]
    cid = r["chunk_id"]
    sec = r["section_heading"][:35]
    score = r["ranking_score"]
    raw = r["raw_similarity"]
    p_prev = r["passage_text"].replace("\n", " ")[:60].encode("ascii", "replace").decode("ascii")
    print(f"[{rank}] {cid} | Sec: '{sec}' | Score: {score} (Raw: {raw})")
    print(f"     Preview: {p_prev}...")
