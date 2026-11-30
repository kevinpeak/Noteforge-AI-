"""Load supported lecture files into a shared list of page/slide text blocks.

Supported formats:
- PDF: selectable text extracted page by page with pdfplumber.
- PPTX: slide text, bullets, tables, and speaker notes extracted with python-pptx.

The returned list is intentionally format-neutral: each item represents one
source unit (a PDF page or a PowerPoint slide), so the same summary and quiz
engines can work with either format.
"""

from __future__ import annotations

from pathlib import Path
import re

from noteforge.pdf_pages import extract_pdf_pages, clean_pdf_text


def _clean_block(text: str) -> str:
    text = (text or "").replace("\u00a0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _paragraph_text(paragraph) -> str:
    text = (paragraph.text or "").strip()
    if not text:
        return ""
    # Preserve bullet/list hierarchy as readable text without relying on theme fonts.
    level = getattr(paragraph, "level", 0) or 0
    prefix = "  " * min(level, 4) + "• "
    return prefix + text


def _extract_pptx_slides(path: Path) -> list[str]:
    try:
        from pptx import Presentation
    except ImportError as error:
        raise RuntimeError(
            "PowerPoint support needs python-pptx. In your project terminal run: "
            "python -m pip install python-pptx"
        ) from error

    try:
        presentation = Presentation(str(path))
    except Exception as error:
        raise RuntimeError(f"Unable to open this PowerPoint file: {error}") from error

    slides_text: list[str] = []

    for slide_number, slide in enumerate(presentation.slides, start=1):
        blocks: list[str] = []

        # Shapes are traversed in slide order, preserving the authored layout order.
        for shape in slide.shapes:
            if getattr(shape, "has_text_frame", False):
                paragraphs = [
                    value for value in (_paragraph_text(p) for p in shape.text_frame.paragraphs)
                    if value
                ]
                if paragraphs:
                    # Titles/headings are retained as their own lines.
                    blocks.extend(paragraphs)

            if getattr(shape, "has_table", False):
                for row in shape.table.rows:
                    cells = [re.sub(r"\s+", " ", cell.text or "").strip() for cell in row.cells]
                    cells = [cell for cell in cells if cell]
                    if cells:
                        blocks.append(" | ".join(cells))

        # Speaker notes often contain the lecturer's explanation beyond slide bullets.
        # Only read a notes slide that already exists; do not create one.
        if getattr(slide, "has_notes_slide", False):
            try:
                notes = (slide.notes_slide.notes_text_frame.text or "").strip()
                if notes:
                    blocks.extend(["Speaker Notes:", notes])
            except Exception:
                # A malformed or unusual notes placeholder should not discard slide text.
                pass

        slide_text = _clean_block("\n".join(blocks))
        slides_text.append(slide_text)

    if not any(slide.strip() for slide in slides_text):
        raise ValueError(
            "No selectable text was found in this PowerPoint. It may contain only images. "
            "Image-based slides need OCR or visual extraction, which is not enabled yet."
        )

    return slides_text


def extract_document_pages(file_path: str | Path) -> list[str]:
    """Return one text block per PDF page or PowerPoint slide."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"Study material not found: {path}")

    suffix = path.suffix.lower()
    if suffix == ".pdf":
        pages = extract_pdf_pages(str(path))
        return [clean_pdf_text(page) for page in pages]

    if suffix == ".pptx":
        return _extract_pptx_slides(path)

    if suffix == ".ppt":
        raise ValueError(
            "The older .ppt format is not supported directly. Open it in PowerPoint "
            "and use Save As → .pptx, then upload the .pptx file."
        )

    raise ValueError(
        "Unsupported file type. Upload a PDF (.pdf) or PowerPoint presentation (.pptx)."
    )


def clean_document_text(text: str) -> str:
    """Format-neutral text cleanup used after loading each source unit."""
    return _clean_block(text)
