"""Page-preserving text extraction for slide-style PDFs."""

from pathlib import Path
import re
import pdfplumber


def extract_pdf_pages(pdf_path):
    """Return one extracted text string per PDF page."""
    path = Path(pdf_path)
    if not path.is_file():
        raise FileNotFoundError(f"PDF not found: {path}")

    pages = []
    try:
        with pdfplumber.open(str(path)) as pdf:
            for page in pdf.pages:
                pages.append(page.extract_text() or "")
    except Exception as error:
        raise RuntimeError(f"Unable to read PDF pages: {error}") from error

    if not any(page.strip() for page in pages):
        raise ValueError(
            "No selectable text was found. This may be a scanned/image-only PDF."
        )

    return pages


def clean_pdf_text(text):
    """Normalize PDF page text while preserving meaningful line breaks."""
    text = (text or "").replace("\u00a0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{2,}", "\n", text)
    return text.strip()
