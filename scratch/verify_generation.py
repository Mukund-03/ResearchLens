import json
import sys
import urllib.request

sys.stdout.reconfigure(encoding="utf-8")

doc_id = "doc_24230bbb72d99346"
req = urllib.request.Request(
    f"http://localhost:8000/api/generation/{doc_id}/synthesis",
    data=json.dumps({
        "question": "What sensors does the system use to monitor water quality?",
        "top_k": 3,
        "temperature": 0.1,
    }).encode("utf-8"),
    headers={"Content-Type": "application/json"},
    method="POST",
)

try:
    with urllib.request.urlopen(req) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        print("Answer:", data.get("answer_text"))
        print("\nModel:", data.get("model"))
        print("Citations count:", len(data.get("citations", [])))
        for c in data.get("citations", []):
            cid = c.get("citation_id")
            pages = c.get("page_numbers")
            heading = c.get("section_heading")
            print(f"  Citation [{cid}]: Pages={pages}, Heading={heading}")
        print("\nRetrieved passages count:", len(data.get("retrieved_passages", [])))
        for p in data.get("retrieved_passages", []):
            chunk = p.get("chunk_id")
            cos_sim = p.get("cosine_similarity")
            raw_sim = p.get("raw_similarity")
            rank_sc = p.get("ranking_score")
            print(f"  Passage {chunk}: cosine_sim={cos_sim:.4f}, raw_sim={raw_sim:.4f}, ranking_score={rank_sc:.4f}")
except Exception as e:
    print("Generation failed:", e)
