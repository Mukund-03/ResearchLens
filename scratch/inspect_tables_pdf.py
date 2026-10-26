import pypdfium2 as pdfium

pdf = pdfium.PdfDocument("C:/Users/ASUS/.gemini/antigravity-ide/brain/1f17e277-ac34-4271-aebc-8a7978de7232/.user_uploaded/media_1792414403138.pdf")
print("Total pages:", len(pdf))
for i, page in enumerate(pdf):
    text = page.get_textpage().get_text_range()
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    table_lines = [l for l in lines if "table" in l.lower()]
    print(f"Page {i+1}: {len(lines)} lines. 'Table' occurrences: {table_lines}")
