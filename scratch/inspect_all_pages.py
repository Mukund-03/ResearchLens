import pypdfium2 as pdfium

pdf = pdfium.PdfDocument("C:/Users/ASUS/.gemini/antigravity-ide/brain/1f17e277-ac34-4271-aebc-8a7978de7232/.user_uploaded/media_1792414403138.pdf")
for i, page in enumerate(pdf):
    text = page.get_textpage().get_text_range()
    safe_text = text.encode("ascii", errors="replace").decode("ascii")
    print(f"=== PAGE {i+1} ===")
    print(safe_text[:300].strip())
