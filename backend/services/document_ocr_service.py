"""OCR engine for images and scanned PDFs using PaddleOCR / RapidOCR ONNX models."""

from __future__ import annotations

import io
import re
import threading
from typing import Any

import pymupdf
import numpy as np
from PIL import Image

from utils.logging_utils import get_error_logger

logger = get_error_logger()

_OCR_LOCK = threading.Lock()
_CACHED_OCR_ENGINE: tuple[str, Any] | None = None


def _get_ocr_engine() -> tuple[str, Any]:
    """Lazily initializes PaddleOCR if installed, else RapidOCR (PaddleOCR ONNX models)."""
    global _CACHED_OCR_ENGINE
    if _CACHED_OCR_ENGINE is not None:
        return _CACHED_OCR_ENGINE

    with _OCR_LOCK:
        if _CACHED_OCR_ENGINE is not None:
            return _CACHED_OCR_ENGINE
        try:
            from paddleocr import PaddleOCR  # type: ignore

            engine = PaddleOCR(use_angle_cls=True, lang="en", show_log=False)
            _CACHED_OCR_ENGINE = ("paddleocr", engine)
            return _CACHED_OCR_ENGINE
        except Exception:
            pass

        try:
            from rapidocr_onnxruntime import RapidOCR

            engine = RapidOCR()
            _CACHED_OCR_ENGINE = ("rapidocr_paddle_onnx", engine)
            return _CACHED_OCR_ENGINE
        except Exception as exc:
            logger.warning("No OCR runtime available: %s", exc)
            _CACHED_OCR_ENGINE = ("unavailable", None)
            return _CACHED_OCR_ENGINE


def _run_ocr_on_rgb_array(image_rgb: np.ndarray) -> tuple[str, list[dict[str, Any]]]:
    """Runs OCR on an RGB numpy array and returns normalized detections with coordinates."""
    engine_name, engine = _get_ocr_engine()
    if engine is None:
        raise RuntimeError(
            "OCR engine unavailable. Install rapidocr-onnxruntime or paddleocr."
        )

    detections: list[dict[str, Any]] = []
    if engine_name == "paddleocr":
        raw = engine.ocr(image_rgb, cls=True)
        for page_items in raw or []:
            for entry in page_items or []:
                box, text_conf = entry
                text = str(text_conf[0]).strip()
                conf = float(text_conf[1]) if len(text_conf) > 1 else 0.85
                if text:
                    xs = [float(p[0]) for p in box]
                    ys = [float(p[1]) for p in box]
                    detections.append(
                        {
                            "text": text,
                            "confidence": conf,
                            "x_min": min(xs),
                            "x_max": max(xs),
                            "y_center": sum(ys) / len(ys),
                        }
                    )
    else:
        result, _ = engine(image_rgb)
        for entry in result or []:
            box, text, conf = entry[0], str(entry[1]).strip(), float(entry[2])
            if text:
                xs = [float(p[0]) for p in box]
                ys = [float(p[1]) for p in box]
                detections.append(
                    {
                        "text": text,
                        "confidence": conf,
                        "x_min": min(xs),
                        "x_max": max(xs),
                        "y_center": sum(ys) / len(ys),
                    }
                )
    return engine_name, detections


def _cluster_ocr_boxes_into_lines(detections: list[dict[str, Any]], y_tol: float = 16.0) -> list[list[dict[str, Any]]]:
    """Groups OCR bounding boxes into visual horizontal lines ordered top-to-bottom, left-to-right."""
    if not detections:
        return []
    sorted_items = sorted(detections, key=lambda d: (d["y_center"], d["x_min"]))
    lines: list[list[dict[str, Any]]] = []
    current_line: list[dict[str, Any]] = [sorted_items[0]]
    current_y = sorted_items[0]["y_center"]

    for det in sorted_items[1:]:
        if abs(det["y_center"] - current_y) <= y_tol:
            current_line.append(det)
            current_y = sum(item["y_center"] for item in current_line) / len(current_line)
        else:
            current_line.sort(key=lambda d: d["x_min"])
            lines.append(current_line)
            current_line = [det]
            current_y = det["y_center"]

    current_line.sort(key=lambda d: d["x_min"])
    lines.append(current_line)
    return lines


def _reconstruct_table_from_lines(lines: list[list[dict[str, Any]]]) -> tuple[list[str], list[dict[str, Any]], list[str]]:
    """
    Reconstructs column headers and product rows from visual OCR lines.
    Supports both multi-column tables and `Key: Value` product lists.
    """
    text_lines = [" | ".join(tok["text"] for tok in line) for line in lines]
    # Filter to lines with >= 2 cells for table reconstruction
    multi_cell_lines = [line for line in lines if len(line) >= 2]
    if len(multi_cell_lines) >= 2:
        # First multi-cell line with mostly non-numeric header-like tokens acts as header
        header_idx = 0
        for idx, line in enumerate(multi_cell_lines):
            non_numeric = sum(
                1 for tok in line if not re.fullmatch(r"[\d.,$₹€/-]+", tok["text"].strip())
            )
            if non_numeric >= max(2, len(line) // 2):
                header_idx = idx
                break

        header_line = multi_cell_lines[header_idx]
        headers = [tok["text"].strip() for tok in header_line]
        # Build column x anchors using header centers
        anchors = [(tok["x_min"] + tok["x_max"]) / 2.0 for tok in header_line]

        rows: list[dict[str, Any]] = []
        for line in multi_cell_lines[header_idx + 1 :]:
            row_dict: dict[str, Any] = {h: "" for h in headers}
            for tok in line:
                center_x = (tok["x_min"] + tok["x_max"]) / 2.0
                nearest_col_idx = min(range(len(anchors)), key=lambda i: abs(anchors[i] - center_x))
                col_name = headers[nearest_col_idx]
                existing = row_dict[col_name]
                row_dict[col_name] = f"{existing} {tok['text']}".strip() if existing else tok["text"].strip()
            if any(str(v).strip() for v in row_dict.values()):
                rows.append(row_dict)

        if rows:
            return headers, rows, text_lines

    return [], [], text_lines


def extract_ocr_from_image_bytes(image_bytes: bytes) -> dict[str, Any]:
    """Extracts text and reconstructed table rows from an image byte payload."""
    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    arr = np.array(img)
    engine_name, detections = _run_ocr_on_rgb_array(arr)
    lines = _cluster_ocr_boxes_into_lines(detections)
    columns, rows, text_lines = _reconstruct_table_from_lines(lines)
    raw_text = "\n".join(text_lines)
    return {
        "ocr_engine": engine_name,
        "columns": columns,
        "rows": rows,
        "raw_text": raw_text,
        "detections_count": len(detections),
    }


def extract_ocr_from_pdf_bytes(pdf_bytes: bytes, max_pages: int = 8) -> dict[str, Any]:
    """Renders scanned PDF pages via PyMuPDF and extracts structured text/tables via OCR."""
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    all_rows: list[dict[str, Any]] = []
    columns: list[str] = []
    raw_chunks: list[str] = []
    engine_name = "rapidocr_paddle_onnx"
    total_detections = 0

    try:
        for idx in range(min(doc.page_count, max_pages)):
            page = doc[idx]
            pix = page.get_pixmap(dpi=200)
            img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            res = extract_ocr_from_image_bytes(_image_to_png_bytes(img))
            engine_name = res["ocr_engine"]
            total_detections += res["detections_count"]
            if res["raw_text"]:
                raw_chunks.append(res["raw_text"])
            if res["rows"]:
                if not columns:
                    columns = res["columns"]
                all_rows.extend(res["rows"])
    finally:
        doc.close()

    return {
        "ocr_engine": engine_name,
        "columns": columns,
        "rows": all_rows,
        "raw_text": "\n".join(raw_chunks),
        "detections_count": total_detections,
    }


def _image_to_png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
