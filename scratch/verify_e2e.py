import json
import time
import urllib.request
from pathlib import Path

pdf_path = Path(r"C:/Users/ASUS/.gemini/antigravity-ide/brain/1f17e277-ac34-4271-aebc-8a7978de7232/.user_uploaded/media_1792414403138.pdf")
pdf_bytes = pdf_path.read_bytes()

boundary = "----WebKitFormBoundary7MA4YWxkTrZu0gW"
body_parts = [
    f"--{boundary}".encode("ascii"),
    b'Content-Disposition: form-data; name="file"; filename="ReasearchPaper2doc.pdf"',
    b"Content-Type: application/pdf",
    b"",
    pdf_bytes,
    f"--{boundary}--".encode("ascii"),
    b"",
]
body = b"\r\n".join(body_parts)

req = urllib.request.Request(
    "http://localhost:8000/api/documents/upload",
    data=body,
    headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    method="POST",
)

with urllib.request.urlopen(req) as resp:
    upload_res = json.loads(resp.read().decode("utf-8"))
    print("Upload result:", upload_res)

doc_id = upload_res["document_id"]
print("Polling status for:", doc_id)

for _ in range(60):
    with urllib.request.urlopen(f"http://localhost:8000/api/documents/{doc_id}/status") as resp:
        status_res = json.loads(resp.read().decode("utf-8"))
        print(f"Status: stage {status_res['stage']}/5 ({status_res['stage_name']}) - {status_res['status']}")
        if status_res["status"] in ("ready", "error"):
            break
    time.sleep(2)

print("\n--- 1. Testing Figures Endpoint ---")
with urllib.request.urlopen(f"http://localhost:8000/api/documents/{doc_id}/figures") as resp:
    fig_data = json.loads(resp.read().decode("utf-8"))
    print(f"Total figures returned: {fig_data['count']}")
    first_fig = fig_data["figures"][0]
    print(f"First figure: id={first_fig['element_id']}, has_img={first_fig['has_image']}, url={first_fig['image_url']}")

print("\n--- 2. Testing Figure Image Byte Retrieval (FastAPI) ---")
img_url_backend = f"http://localhost:8000{first_fig['image_url']}"
with urllib.request.urlopen(img_url_backend) as resp:
    img_bytes = resp.read()
    content_type = resp.headers.get("Content-Type")
    print(f"Backend image status: {resp.status}, Content-Type: {content_type}, Size: {len(img_bytes)} bytes")

print("\n--- 3. Testing Figure Image Byte Retrieval (via Vite Proxy: 5173) ---")
img_url_vite = f"http://localhost:5173{first_fig['image_url']}"
with urllib.request.urlopen(img_url_vite) as resp:
    img_bytes_vite = resp.read()
    content_type_vite = resp.headers.get("Content-Type")
    print(f"Vite proxy image status: {resp.status}, Content-Type: {content_type_vite}, Size: {len(img_bytes_vite)} bytes")

print("\n--- 4. Testing Tables Endpoint ---")
with urllib.request.urlopen(f"http://localhost:8000/api/documents/{doc_id}/tables") as resp:
    table_data = json.loads(resp.read().decode("utf-8"))
    print(f"Total tables: {table_data['count']}")

print("\n--- 5. Testing Evidence Search & Cosine Similarity ---")
search_req = urllib.request.Request(
    f"http://localhost:8000/api/retrieval/{doc_id}/search",
    data=json.dumps({"query": "What sensors are used for water monitoring?", "top_k": 3}).encode("utf-8"),
    headers={"Content-Type": "application/json"},
    method="POST",
)
with urllib.request.urlopen(search_req) as resp:
    search_data = json.loads(resp.read().decode("utf-8"))
    print(f"Search total results: {search_data['total_results']}")
    for i, p in enumerate(search_data["results"]):
        print(f"  Result {i+1}: chunk={p['chunk_id']}, cosine_similarity={p.get('cosine_similarity')}, raw_similarity={p.get('raw_similarity')}, ranking_score={p.get('ranking_score')}")

print("\nALL VERIFICATIONS COMPLETE!")
