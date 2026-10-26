import urllib.request, json

url = 'http://localhost:8000/api/documents/doc_24230bbb72d99346/figures'
data = json.loads(urllib.request.urlopen(url).read().decode())
print(f"Total figures: {len(data['figures'])}")
success_count = 0
fail_count = 0

for i, f in enumerate(data['figures']):
    elem_id = f['element_id']
    img_url = f"http://localhost:8000/api/documents/doc_24230bbb72d99346/figures/{elem_id}/image"
    try:
        req = urllib.request.urlopen(img_url)
        content = req.read()
        print(f"[{i+1}/{len(data['figures'])}] {elem_id} (p{f['page_no']}): OK ({len(content)} bytes)")
        success_count += 1
    except Exception as e:
        print(f"[{i+1}/{len(data['figures'])}] {elem_id} (p{f['page_no']}): FAILED ({e})")
        fail_count += 1

print(f"\nSummary: {success_count} succeeded, {fail_count} failed")
