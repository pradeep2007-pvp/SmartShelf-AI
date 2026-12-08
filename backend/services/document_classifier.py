"""Document format classification & scanned-PDF detection using magic bytes and PDF text probing."""

from __future__ import annotations

from dataclasses import dataclass

import pymupdf


@dataclass(frozen=True)
class DocumentClassification:
    """Result of classifying an uploaded file's format and recommended extractor."""

    extension: str
    detected_format: str
    recommended_engine: str
    is_image: bool = False
    is_scanned_pdf: bool = False


def _is_scanned_pdf_bytes(content: bytes) -> bool:
    """Checks whether a PDF contains selectable machine text or only scanned page images."""
    try:
        doc = pymupdf.open(stream=content, filetype="pdf")
    except Exception:
        return False

    try:
        if doc.page_count == 0:
            return False
        total_chars = 0
        has_images = False
        pages_to_check = min(doc.page_count, 5)
        for idx in range(pages_to_check):
            page = doc[idx]
            text = (page.get_text("text") or "").strip()
            total_chars += len(text)
            if page.get_images(full=False):
                has_images = True
        avg_chars = total_chars / max(1, pages_to_check)
        # Scanned PDFs typically have < 25 extractable characters per page alongside embedded images
        return avg_chars < 25 and (has_images or total_chars == 0)
    finally:
        doc.close()


def classify_document(extension: str, content: bytes) -> DocumentClassification:
    """Classifies file format using extension + magic byte verification + scanned PDF check."""
    ext = extension.lower().strip()
    head = content[:16]

    if ext in {".png", ".jpg", ".jpeg"} or head.startswith(b"\x89PNG\r\n\x1a\n") or head.startswith(b"\xff\xd8\xff"):
        fmt = "png" if ext == ".png" or head.startswith(b"\x89PNG") else "jpg"
        return DocumentClassification(
            extension=ext or f".{fmt}",
            detected_format=f"image_{fmt}",
            recommended_engine="ocr",
            is_image=True,
        )

    if ext == ".pdf" or head.startswith(b"%PDF"):
        scanned = _is_scanned_pdf_bytes(content)
        return DocumentClassification(
            extension=".pdf",
            detected_format="scanned_pdf" if scanned else "pdf",
            recommended_engine="ocr_pdf" if scanned else "pdf_parser",
            is_scanned_pdf=scanned,
        )

    if ext in {".xlsx", ".xls"}:
        return DocumentClassification(
            extension=ext,
            detected_format="excel_xlsx" if ext == ".xlsx" else "excel_xls",
            recommended_engine="pandas_excel",
        )

    if ext == ".csv":
        return DocumentClassification(
            extension=ext,
            detected_format="csv",
            recommended_engine="pandas_csv",
        )

    if ext in {".docx", ".doc"}:
        return DocumentClassification(
            extension=ext,
            detected_format="word_docx" if ext == ".docx" else "word_doc",
            recommended_engine="python_docx",
        )

    if ext == ".json":
        return DocumentClassification(
            extension=ext,
            detected_format="json",
            recommended_engine="json_parser",
        )

    if ext == ".xml":
        return DocumentClassification(
            extension=ext,
            detected_format="xml",
            recommended_engine="xml_parser",
        )

    return DocumentClassification(
        extension=ext or ".txt",
        detected_format="text",
        recommended_engine="text_parser",
    )
