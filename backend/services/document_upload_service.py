"""Validation and safe transient handling for uploaded supplier & product documents."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from fastapi import status

from utils.exceptions import AppException

MAX_FILE_SIZE_BYTES = 15 * 1024 * 1024  # 15 MB

ALLOWED_EXTENSIONS: set[str] = {
    ".xlsx",
    ".xls",
    ".csv",
    ".pdf",
    ".docx",
    ".doc",
    ".txt",
    ".json",
    ".xml",
    ".png",
    ".jpg",
    ".jpeg",
}


def validate_upload_payload(filename: str, content: bytes) -> dict[str, Any]:
    """Validates filename, extension, non-empty content, and max file size."""
    clean_name = Path(filename or "").name.strip()
    if not clean_name:
        raise AppException(
            message="Uploaded file must have a valid filename.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="INVALID_FILENAME",
        )

    ext = Path(clean_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        supported = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise AppException(
            message=f"Unsupported file format '{ext or 'none'}'. Supported formats: {supported}",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="UNSUPPORTED_FILE_FORMAT",
        )

    if not content:
        raise AppException(
            message=f"File '{clean_name}' is empty (0 bytes).",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="EMPTY_FILE",
        )

    size_bytes = len(content)
    if size_bytes > MAX_FILE_SIZE_BYTES:
        mb_limit = MAX_FILE_SIZE_BYTES // (1024 * 1024)
        raise AppException(
            message=f"File '{clean_name}' exceeds maximum size limit of {mb_limit} MB.",
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            code="FILE_TOO_LARGE",
        )

    return {
        "filename": clean_name,
        "extension": ext,
        "file_size_bytes": size_bytes,
        "sha256": hashlib.sha256(content).hexdigest(),
    }
