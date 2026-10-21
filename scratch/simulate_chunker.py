import re
from collections import defaultdict
from src.parser import DoclingParser
from src.models import ElementType, ChunkingConfig

path = r"C:\Users\ASUS\.gemini\antigravity-ide\brain\1f17e277-ac34-4271-aebc-8a7978de7232\.user_uploaded\media_1792414403138.pdf"
parser = DoclingParser()
res = parser.parse(path)
doc = res.document

text_to_pages = defaultdict(set)
for el in doc.elements:
    t = " ".join((el.text or "").strip().split())
    if 0 < len(t) < 300:
        p = el.page_no or 1
        text_to_pages[t.lower()].add(p)

recurring = {t for t, pages in text_to_pages.items() if len(pages) >= 2}

meta_patterns = [
    re.compile(r"^\s*ISS[BN](?:\s*Online)?\s*:\s*[\d\s\-X]+", re.IGNORECASE),
    re.compile(r"^\s*(?:DOI\s*:\s*|https?://(?:dx\.)?doi\.org/)?10\.\d{4,9}/", re.IGNORECASE),
    re.compile(r"^\s*Volume\s+\d+\s+Issue\s+[\w\d]+.*Available\s+at\b", re.IGNORECASE),
    re.compile(r"^\s*Vol\.\s*\d+,\s*No\.\s*\d+", re.IGNORECASE),
    re.compile(r"(?:IC\s*Value|SJ\s*Impact\s*Factor|ISRA\s*Journal\s*Impact\s*Factor|Impact\s*Factor)\s*:\s*[\d\.]+", re.IGNORECASE),
    re.compile(r"^\s*(?:©|\(c\)|copyright)\s*[\w\s&.,|:;–\-]+(?:all\s+rights\s+reserved|reserved)", re.IGNORECASE),
    re.compile(r"^\s*\d{4}\s*;\s*IC\s*Value", re.IGNORECASE),
    re.compile(r"^\s*[-–—]\s*$", re.IGNORECASE),
    re.compile(r"^\s*Call\s*:\s*[\d\s+()\-]+.*E-?mail", re.IGNORECASE),
]

def is_header_or_meta(el):
    if el.element_type in (ElementType.PAGE_HEADER, ElementType.PAGE_FOOTER):
        return True
    t_clean = " ".join((el.text or "").strip().split()).lower()
    if not t_clean:
        return False
    if t_clean in recurring:
        return True
    for pat in meta_patterns:
        if pat.search(t_clean):
            return True
    return False

def norm_caption(t):
    cleaned = re.sub(r"^(?:Figure|Fig)\s*[:.]?\s*(?:Fig\s*[:.]?\s*\d+[\w.]*\s*[:.]?)?", "", t, flags=re.IGNORECASE)
    cleaned = re.sub(r"^Fig(?:ure)?\.?\s*\d+[\w.]*\s*[:.]?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"[^\w\s]", " ", cleaned).lower()
    return " ".join(cleaned.split())

def is_bare_fig(t):
    return (t or "").strip().lower() in ("figure", "fig", "fig.", "image", "picture")

cfg = ChunkingConfig()
max_chars = max(200, int(cfg.max_tokens * 3.8))
min_chars = max(40, int(cfg.min_tokens * 3.8))
chunks = []
current_section = None
acc_texts, acc_pages, acc_element_ids = [], [], []
acc_chars = 0
last_caption_norm = None

def finalize():
    global chunks, current_section, acc_texts, acc_pages, acc_element_ids, acc_chars
    if not acc_texts:
        return
    joined = "\n\n".join(acc_texts).strip()
    if joined:
        chunks.append({
            "section": current_section,
            "pages": sorted(list(set(acc_pages))),
            "text": joined,
            "len": len(joined)
        })
    acc_texts, acc_pages, acc_element_ids = [], [], []
    acc_chars = 0

for el in doc.elements:
    if is_header_or_meta(el):
        continue

    if el.element_type in (ElementType.SECTION_HEADER, ElementType.TITLE):
        header_text = (el.text or "").strip()
        if header_text:
            if acc_texts:
                finalize()
            current_section = header_text
        continue

    # Extract text
    text = None
    if el.element_type == ElementType.TABLE:
        text = el.table_markdown or el.text
    elif el.element_type == ElementType.PICTURE:
        if el.caption and not is_bare_fig(el.caption):
            text = f"Figure: {el.caption.strip()}"
        elif el.text and not is_bare_fig(el.text):
            text = el.text.strip()
    elif el.element_type == ElementType.CAPTION:
        if el.text and not is_bare_fig(el.text):
            text = el.text.strip()
    else:
        text = el.text.strip() if el.text else None

    if not text:
        continue

    # Caption deduplication
    if el.element_type in (ElementType.PICTURE, ElementType.CAPTION):
        cnorm = norm_caption(text)
        if cnorm and last_caption_norm and cnorm == last_caption_norm:
            continue
        if cnorm:
            last_caption_norm = cnorm
    else:
        last_caption_norm = None

    p = el.page_no or 1
    added_chars = len(text) + (2 if acc_texts else 0)
    if acc_chars + added_chars > max_chars and acc_chars >= min_chars:
        finalize()

    acc_texts.append(text)
    acc_pages.append(p)
    acc_element_ids.append(el.id)
    acc_chars += added_chars

if acc_texts:
    finalize()

print(f"Total new chunks: {len(chunks)}")
for i, c in enumerate(chunks):
    print(f"Chunk {i:02d}: p={c['pages']} sec={repr(c['section'])} len={c['len']}")
