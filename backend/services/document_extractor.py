"""Multi-format Document Extraction Engine dispatching to format-specific parsers and OCR."""

from __future__ import annotations

import csv
import io
import json
import re
from typing import Any
import xml.etree.ElementTree as ET

from docx import Document as DocxDocument
from fastapi import status
import pandas as pd
import pdfplumber
import pymupdf

from services.document_classifier import DocumentClassification
from services.document_ocr_service import (
    extract_ocr_from_image_bytes,
    extract_ocr_from_pdf_bytes,
)
from utils.exceptions import AppException


def _clean_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and pd.isna(value):
        return ""
    text = str(value).strip()
    if text.lower() in {"nan", "none", "nat", "null"}:
        return ""
    return text


def _looks_like_header_row(cells: list[str]) -> bool:
    """Heuristic to distinguish a real table header row from supplier banner titles or data rows."""
    non_empty = [c.strip() for c in cells if c.strip()]
    if len(non_empty) < 2:
        return False
    numeric_only = sum(
        1 for c in non_empty if re.fullmatch(r"[\d.,$₹€/\s-]+", c)
    )
    # Headers should mostly contain alphabetic words and not look like pure numbers
    alpha_tokens = sum(1 for c in non_empty if re.search(r"[A-Za-z]", c))
    return alpha_tokens >= 2 and numeric_only < len(non_empty)


def _rows_matrix_to_records(matrix: list[list[str]]) -> tuple[list[str], list[dict[str, Any]]]:
    """Finds header row inside a raw 2D matrix and turns remaining rows into records."""
    cleaned_matrix = [[_clean_cell(cell) for cell in row] for row in matrix]
    cleaned_matrix = [row for row in cleaned_matrix if any(cell for cell in row)]
    if not cleaned_matrix:
        return [], []

    header_idx = 0
    for idx, row in enumerate(cleaned_matrix[:12]):
        if _looks_like_header_row(row):
            header_idx = idx
            break

    raw_headers = cleaned_matrix[header_idx]
    headers: list[str] = []
    seen_counts: dict[str, int] = {}
    for col_i, h in enumerate(raw_headers):
        base = h.strip() or f"column_{col_i + 1}"
        count = seen_counts.get(base, 0) + 1
        seen_counts[base] = count
        headers.append(base if count == 1 else f"{base}_{count}")

    records: list[dict[str, Any]] = []
    for row in cleaned_matrix[header_idx + 1 :]:
        # Skip repeated header rows inside multi-page tables
        trimmed = row[: len(headers)]
        if trimmed == raw_headers[: len(trimmed)]:
            continue
        record: dict[str, Any] = {}
        non_empty_count = 0
        for col_i, header in enumerate(headers):
            val = row[col_i] if col_i < len(row) else ""
            record[header] = val
            if val:
                non_empty_count += 1
        if non_empty_count >= 1:
            records.append(record)

    # Drop completely empty trailing columns
    active_headers = [
        h for h in headers if any(str(rec.get(h, "")).strip() for rec in records) or not h.startswith("column_")
    ]
    if not active_headers:
        active_headers = headers
    filtered_records = [{h: rec.get(h, "") for h in active_headers} for rec in records]
    return active_headers, filtered_records


def _extract_structured_text_blocks(raw_text: str) -> tuple[list[str], list[dict[str, Any]]]:
    """
    Extracts records from plain/OCR text supporting:
    1) Delimited tables (CSV, TSV, pipe `|`, multi-space aligned columns)
    2) Repeating `Key: Value` blocks separated by blank lines or `---` dividers
    """
    lines = [ln.rstrip() for ln in raw_text.splitlines()]
    non_empty = [ln.strip() for ln in lines if ln.strip()]
    if not non_empty:
        return [], []

    # Check delimiter-separated lines first (`|`, `\t`, `,`, `;`)
    for sep in ("|", "\t", ";", ","):
        sep_lines = [ln for ln in non_empty if ln.count(sep) >= 2]
        if len(sep_lines) >= 2:
            matrix = []
            for ln in sep_lines:
                parts = [p.strip() for p in ln.strip("|").split(sep)]
                if any(parts) and not all(re.fullmatch(r"[-:=]+", p) for p in parts if p):
                    matrix.append(parts)
            cols, recs = _rows_matrix_to_records(matrix)
            if recs:
                return cols, recs

    # Check repeating `Key: Value` blocks
    kv_pattern = re.compile(r"^\s*([A-Za-z][A-Za-z0-9 _/().-]{1,45}?)\s*[:=-]\s+(.+?)\s*$")
    blocks: list[dict[str, str]] = []
    current_block: dict[str, str] = {}

    for line in lines:
        stripped = line.strip()
        if not stripped or re.fullmatch(r"[-_=*]{3,}", stripped):
            if current_block:
                blocks.append(current_block)
                current_block = {}
            continue

        # Support inline pipe/semicolon-delimited `Key: Val | Key2: Val2` on one line
        segments = (
            [s.strip() for s in stripped.split("|")]
            if "|" in stripped and ":" in stripped
            else [stripped]
        )
        matched_any = False
        for seg in segments:
            m = kv_pattern.match(seg)
            if m:
                matched_any = True
                k, v = m.group(1).strip(), m.group(2).strip()
                if k in current_block:
                    blocks.append(current_block)
                    current_block = {}
                current_block[k] = v
        if not matched_any and current_block and "|" not in stripped:
            continue
        elif matched_any and len(segments) >= 2:
            # Inline single-line record -> flush cleanly as one item row
            blocks.append(current_block)
            current_block = {}

    if current_block:
        blocks.append(current_block)

    if blocks:
        columns: list[str] = []
        for blk in blocks:
            for key in blk:
                if key not in columns:
                    columns.append(key)
        normalized_rows = [{col: blk.get(col, "") for col in columns} for blk in blocks]
        return columns, normalized_rows

    # Multi-space tabular text (common in plain-text invoices / PDFs without borders)
    space_rows = [re.split(r"\s{2,}", ln) for ln in non_empty if len(re.split(r"\s{2,}", ln)) >= 2]
    if len(space_rows) >= 2:
        return _rows_matrix_to_records(space_rows)

    return [], []


def _flatten_dict(obj: Any, prefix: str = "") -> dict[str, str]:
    """Flattens nested JSON objects cleanly (`supplier.name` -> `supplier name`)."""
    flat: dict[str, str] = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            key_label = f"{prefix} {k}".strip() if prefix else str(k)
            if isinstance(v, dict):
                flat.update(_flatten_dict(v, key_label))
            elif isinstance(v, list):
                if all(not isinstance(item, (dict, list)) for item in v):
                    flat[key_label] = ", ".join(_clean_cell(x) for x in v if _clean_cell(x))
            else:
                flat[key_label] = _clean_cell(v)
    return flat


def _extract_excel(content: bytes, fmt: str) -> tuple[list[str], list[dict[str, Any]], list[str]]:
    engine = "openpyxl" if fmt == "excel_xlsx" else "xlrd"
    try:
        excel_file = pd.ExcelFile(io.BytesIO(content), engine=engine)
    except Exception as exc:
        raise AppException(
            message=f"Could not read Excel workbook: {exc}",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="CORRUPTED_EXCEL",
        ) from exc

    all_records: list[dict[str, Any]] = []
    columns: list[str] = []
    sheet_names: list[str] = []

    for sheet_name in excel_file.sheet_names:
        df = pd.read_excel(excel_file, sheet_name=sheet_name, header=None, dtype=str)
        if df.empty:
            continue
        matrix = [[_clean_cell(v) for v in row] for row in df.values.tolist()]
        sheet_cols, sheet_recs = _rows_matrix_to_records(matrix)
        if sheet_recs:
            sheet_names.append(str(sheet_name))
            for c in sheet_cols:
                if c not in columns:
                    columns.append(c)
            for rec in sheet_recs:
                normalized = {c: rec.get(c, "") for c in columns}
                all_records.append(normalized)

    return columns, all_records, sheet_names


def _extract_csv(content: bytes) -> tuple[list[str], list[dict[str, Any]]]:
    decoded = ""
    for enc in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            decoded = content.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if not decoded.strip():
        return [], []

    sample = decoded[:4096]
    delimiter = ","
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        delimiter = dialect.delimiter
    except Exception:
        pass

    reader = csv.reader(io.StringIO(decoded), delimiter=delimiter)
    matrix = [row for row in reader if any(cell.strip() for cell in row)]
    return _rows_matrix_to_records(matrix)


def _extract_pdf(content: bytes) -> dict[str, Any]:
    """Extracts tables/text via pdfplumber + PyMuPDF; routes to OCR only for scanned/image PDFs."""
    columns: list[str] = []
    records: list[dict[str, Any]] = []
    raw_texts: list[str] = []

    try:
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            for page in pdf.pages:
                text = page.extract_text() or ""
                if text.strip():
                    raw_texts.append(text)
                tables = page.extract_tables() or []
                if not tables:
                    tables = (
                        page.extract_tables(
                            {
                                "vertical_strategy": "text",
                                "horizontal_strategy": "text",
                            }
                        )
                        or []
                    )
                for tbl in tables:
                    tcols, trecs = _rows_matrix_to_records(tbl)
                    if trecs:
                        for c in tcols:
                            if c not in columns:
                                columns.append(c)
                        for rec in trecs:
                            records.append({c: rec.get(c, "") for c in columns})
    except Exception:
        pass

    if records:
        return {
            "engine": "pdfplumber_tables",
            "used_ocr": False,
            "columns": columns,
            "rows": records,
            "raw_text": "\n".join(raw_texts),
        }

    # Fallback: PyMuPDF word/line extraction (avoids OCR on digital PDFs without borders)
    try:
        doc = pymupdf.open(stream=content, filetype="pdf")
        try:
            for page in doc:
                txt = (page.get_text("text") or "").strip()
                if txt:
                    raw_texts.append(txt)
                words = page.get_text("words") or []
                if words:
                    # Cluster digital words by visual horizontal line (y0 tolerance 6pt)
                    words_sorted = sorted(words, key=lambda w: (round(w[1], 1), w[0]))
                    visual_rows: list[list[str]] = []
                    cur_y = words_sorted[0][1]
                    cur_words: list[tuple[float, str]] = []
                    for w in words_sorted:
                        if abs(w[1] - cur_y) <= 6.0:
                            cur_words.append((w[0], str(w[4])))
                        else:
                            cur_words.sort(key=lambda item: item[0])
                            visual_rows.append([item[1] for item in cur_words])
                            cur_y = w[1]
                            cur_words = [(w[0], str(w[4]))]
                    if cur_words:
                        cur_words.sort(key=lambda item: item[0])
                        visual_rows.append([item[1] for item in cur_words])
                    tcols, trecs = _rows_matrix_to_records(visual_rows)
                    if trecs:
                        for c in tcols:
                            if c not in columns:
                                columns.append(c)
                        for rec in trecs:
                            records.append({c: rec.get(c, "") for c in columns})
        finally:
            doc.close()
    except Exception as exc:
        raise AppException(
            message=f"Could not read PDF document: {exc}",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="CORRUPTED_PDF",
        ) from exc

    if records:
        return {
            "engine": "pymupdf_layout_parser",
            "used_ocr": False,
            "columns": columns,
            "rows": records,
            "raw_text": "\n".join(raw_texts),
        }

    combined_text = "\n".join(raw_texts).strip()
    if len(combined_text) >= 25:
        tcols, trecs = _extract_structured_text_blocks(combined_text)
        if trecs:
            return {
                "engine": "pymupdf_text_parser",
                "used_ocr": False,
                "columns": tcols,
                "rows": trecs,
                "raw_text": combined_text,
            }

    # If selectable text yielded nothing usable, fall back to scanned PDF OCR
    ocr_res = extract_ocr_from_pdf_bytes(content)
    cols = ocr_res["columns"]
    rows = ocr_res["rows"]
    if not rows and ocr_res["raw_text"]:
        cols, rows = _extract_structured_text_blocks(ocr_res["raw_text"])

    return {
        "engine": ocr_res["ocr_engine"],
        "used_ocr": True,
        "columns": cols,
        "rows": rows,
        "raw_text": ocr_res["raw_text"],
    }


def _extract_docx(content: bytes, is_legacy_doc: bool) -> dict[str, Any]:
    if not is_legacy_doc:
        try:
            doc = DocxDocument(io.BytesIO(content))
        except Exception as exc:
            raise AppException(
                message=f"Could not parse Word DOCX file: {exc}",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="CORRUPTED_DOCX",
            ) from exc

        columns: list[str] = []
        records: list[dict[str, Any]] = []
        for tbl in doc.tables:
            matrix = [[cell.text.strip() for cell in row.cells] for row in tbl.rows]
            tcols, trecs = _rows_matrix_to_records(matrix)
            if trecs:
                for c in tcols:
                    if c not in columns:
                        columns.append(c)
                for rec in trecs:
                    records.append({c: rec.get(c, "") for c in columns})

        para_text = "\n".join(p.text.strip() for p in doc.paragraphs if p.text.strip())
        if not records and para_text:
            columns, records = _extract_structured_text_blocks(para_text)

        return {
            "engine": "python_docx",
            "columns": columns,
            "rows": records,
            "raw_text": para_text,
        }

    # Legacy .doc handling: support plain text / UTF-8 saved as .doc or return explicit guidance
    decoded = content.decode("utf-8", errors="ignore")
    cols, recs = _extract_structured_text_blocks(decoded)
    if recs:
        return {
            "engine": "legacy_doc_text_fallback",
            "columns": cols,
            "rows": recs,
            "raw_text": decoded[:4000],
        }
    raise AppException(
        message="Legacy binary .doc file could not be parsed cleanly. Please re-save as .docx, .xlsx, or .pdf.",
        status_code=status.HTTP_400_BAD_REQUEST,
        code="LEGACY_DOC_UNSUPPORTED",
    )


def _extract_json(content: bytes) -> tuple[list[str], list[dict[str, Any]], str]:
    try:
        parsed = json.loads(content.decode("utf-8-sig"))
    except Exception as exc:
        raise AppException(
            message=f"Invalid JSON document: {exc}",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="CORRUPTED_JSON",
        ) from exc

    items: list[Any] = []
    if isinstance(parsed, list):
        items = parsed
    elif isinstance(parsed, dict):
        for key in ("products", "items", "inventory", "records", "data", "catalog", "rows"):
            val = parsed.get(key)
            if isinstance(val, list):
                items = val
                break
        if not items:
            # Find first list of dicts inside top-level object
            for val in parsed.values():
                if isinstance(val, list) and val and isinstance(val[0], dict):
                    items = val
                    break
        if not items:
            items = [parsed]

    flat_rows = [_flatten_dict(item) for item in items if isinstance(item, dict)]
    columns: list[str] = []
    for row in flat_rows:
        for k in row:
            if k not in columns:
                columns.append(k)
    normalized = [{c: row.get(c, "") for c in columns} for row in flat_rows if any(row.values())]
    return columns, normalized, json.dumps(parsed, indent=2)[:2000]


def _extract_xml(content: bytes) -> tuple[list[str], list[dict[str, Any]], str]:
    try:
        root = ET.fromstring(content.decode("utf-8-sig"))
    except Exception as exc:
        raise AppException(
            message=f"Invalid XML document: {exc}",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="CORRUPTED_XML",
        ) from exc

    # Collect repeated child/grandchild record elements
    candidates: list[ET.Element] = []
    for tag in ("product", "item", "row", "record", "entry", "sku"):
        found = root.findall(f".//{tag}")
        if found:
            candidates = found
            break
    if not candidates:
        candidates = [child for child in root if len(list(child)) > 0 or child.attrib]
    if not candidates and len(list(root)) > 0:
        candidates = [root]

    rows: list[dict[str, str]] = []
    columns: list[str] = []
    for elem in candidates:
        rec: dict[str, str] = {}
        for attr_k, attr_v in elem.attrib.items():
            rec[attr_k.strip()] = _clean_cell(attr_v)
        for child in elem:
            tag_name = child.tag.split("}")[-1].strip()
            if len(list(child)) > 0:
                for sub in child:
                    sub_name = sub.tag.split("}")[-1].strip()
                    rec[f"{tag_name} {sub_name}"] = _clean_cell(sub.text)
            else:
                rec[tag_name] = _clean_cell(child.text)
        if any(rec.values()):
            for k in rec:
                if k not in columns:
                    columns.append(k)
            rows.append(rec)

    normalized = [{c: r.get(c, "") for c in columns} for r in rows]
    return columns, normalized, ET.tostring(root, encoding="unicode")[:2000]


def extract_document_content(
    classification: DocumentClassification,
    content: bytes,
) -> dict[str, Any]:
    """Runs the format-specific extractor or OCR pipeline and builds column samples."""
    fmt = classification.detected_format
    used_ocr = False
    engine = classification.recommended_engine
    columns: list[str] = []
    rows: list[dict[str, Any]] = []
    raw_text = ""
    sheets: list[str] = []

    if fmt in {"excel_xlsx", "excel_xls"}:
        columns, rows, sheets = _extract_excel(content, fmt)
        engine = "pandas_openpyxl" if fmt == "excel_xlsx" else "pandas_xlrd"
    elif fmt == "csv":
        columns, rows = _extract_csv(content)
        engine = "pandas_csv"
    elif fmt in {"pdf", "scanned_pdf"}:
        pdf_res = _extract_pdf(content)
        engine = pdf_res["engine"]
        used_ocr = pdf_res["used_ocr"]
        columns = pdf_res["columns"]
        rows = pdf_res["rows"]
        raw_text = pdf_res["raw_text"]
    elif fmt in {"word_docx", "word_doc"}:
        doc_res = _extract_docx(content, is_legacy_doc=(fmt == "word_doc"))
        engine = doc_res["engine"]
        columns = doc_res["columns"]
        rows = doc_res["rows"]
        raw_text = doc_res["raw_text"]
    elif fmt == "json":
        columns, rows, raw_text = _extract_json(content)
        engine = "json_parser"
    elif fmt == "xml":
        columns, rows, raw_text = _extract_xml(content)
        engine = "xml_parser"
    elif fmt.startswith("image_"):
        ocr_res = extract_ocr_from_image_bytes(content)
        engine = ocr_res["ocr_engine"]
        used_ocr = True
        columns = ocr_res["columns"]
        rows = ocr_res["rows"]
        raw_text = ocr_res["raw_text"]
        if not rows and raw_text:
            columns, rows = _extract_structured_text_blocks(raw_text)
    else:
        raw_text = content.decode("utf-8-sig", errors="replace")
        columns, rows = _extract_structured_text_blocks(raw_text)
        engine = "python_text_parser"

    if not rows or not columns:
        raise AppException(
            message="No structured product rows could be extracted from this document. Verify the document contains readable product fields.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="NO_PRODUCT_DATA_EXTRACTED",
        )

    samples_by_col: dict[str, list[str]] = {}
    for col in columns:
        vals: list[str] = []
        for row in rows[:20]:
            v = _clean_cell(row.get(col, ""))
            if v and v not in vals:
                vals.append(v)
            if len(vals) >= 5:
                break
        samples_by_col[col] = vals

    return {
        "detected_format": "scanned_pdf" if (used_ocr and fmt == "pdf") else fmt,
        "extraction_engine": engine,
        "used_ocr": used_ocr,
        "sheets": sheets,
        "columns": columns,
        "rows": rows,
        "sample_values_by_column": samples_by_col,
        "raw_text_preview": raw_text[:1500],
    }
