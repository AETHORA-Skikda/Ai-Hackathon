
import io


def _ocr_pdf(doc):
    try:
        import pytesseract
        from PIL import Image
    except ImportError:
        return ""
    out = []
    for page in doc:
        pix = page.get_pixmap(dpi=200)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        out.append(pytesseract.image_to_string(img, lang="ara+fra"))
    return "\n".join(out)


def extract_text(data: bytes, filename: str) -> str:
    name = filename.lower()
    if name.endswith(".pdf"):
        import fitz  # PyMuPDF
        doc = fitz.open(stream=data, filetype="pdf")
        text = "\n".join(p.get_text() for p in doc)
        if len(text.strip()) < 40:          # PDF scanné -> OCR
            text = _ocr_pdf(doc)
        return text
    if name.endswith(".docx"):
        import docx
        d = docx.Document(io.BytesIO(data))
        parts = [p.text for p in d.paragraphs]
        for tb in d.tables:                 # les PV contiennent souvent des tableaux
            for row in tb.rows:
                parts.append(" : ".join(c.text.strip() for c in row.cells))
        return "\n".join(parts)
    if name.endswith(".txt"):
        for enc in ("utf-8", "cp1256", "latin-1"):
            try:
                return data.decode(enc)
            except UnicodeDecodeError:
                pass
    raise ValueError("PDF / DOCX / TXT")