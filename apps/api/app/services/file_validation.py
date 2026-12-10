"""Deterministic invoice-file validation (no database or HTTP dependencies)."""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import anyio
import pymupdf

from app.core.config import Settings
from app.core.errors import AppError

ALLOWED_EXTENSIONS: dict[str, str] = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}
ALLOWED_MIME_TYPES = frozenset(ALLOWED_EXTENSIONS.values())

_CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f]")
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_JPEG_SIGNATURE = b"\xff\xd8\xff"
_PDF_SIGNATURE = b"%PDF-"


@dataclass(frozen=True)
class ValidatedUpload:
    filename: str
    extension: str
    mime_type: str
    data: bytes
    checksum: str
    page_count: int


def normalize_mime(value: str | None) -> str:
    if not value:
        return ""
    return value.split(";", 1)[0].strip().lower()


def detect_mime_type(data: bytes) -> str | None:
    if data.startswith(_PDF_SIGNATURE):
        return "application/pdf"
    if data.startswith(_JPEG_SIGNATURE):
        return "image/jpeg"
    if data.startswith(_PNG_SIGNATURE):
        return "image/png"
    return None


def sanitize_filename(value: str | None) -> str:
    if not value:
        return "document"
    name = value.replace("\\", "/").split("/")[-1]
    name = _CONTROL_CHARACTERS.sub("", name).strip()
    return name[:255] or "document"


async def validate_upload(
    *,
    filename: str | None,
    declared_mime: str | None,
    data: bytes,
    settings: Settings,
) -> ValidatedUpload:
    max_bytes = settings.max_upload_mb * 1024 * 1024
    if len(data) > max_bytes:
        raise AppError(
            "file_too_large",
            f"Files are limited to {settings.max_upload_mb} MB.",
            status_code=413,
            details={"max_upload_mb": settings.max_upload_mb},
        )
    if not data:
        raise AppError("invalid_file", "The uploaded file is empty.", status_code=422)

    safe_name = sanitize_filename(filename)
    extension = Path(safe_name).suffix.lower()
    expected_mime = ALLOWED_EXTENSIONS.get(extension)
    if expected_mime is None:
        raise AppError(
            "unsupported_file_type",
            "Only PDF, JPG, JPEG and PNG files are supported.",
            status_code=415,
        )

    normalized_declared = normalize_mime(declared_mime)
    if normalized_declared not in ALLOWED_MIME_TYPES:
        raise AppError(
            "unsupported_file_type",
            "The declared file type is not supported.",
            status_code=415,
        )

    detected_mime = detect_mime_type(data)
    if detected_mime is None:
        raise AppError(
            "invalid_file",
            "The file content does not match a supported document type.",
            status_code=422,
        )
    if detected_mime != normalized_declared or detected_mime != expected_mime:
        raise AppError(
            "unsupported_file_type",
            "The file extension, declared type and content do not match.",
            status_code=415,
        )

    page_count = await _count_pages(data, detected_mime, settings.max_pages)
    checksum = hashlib.sha256(data).hexdigest()

    return ValidatedUpload(
        filename=safe_name,
        extension=extension,
        mime_type=detected_mime,
        data=data,
        checksum=checksum,
        page_count=page_count,
    )


async def _count_pages(data: bytes, mime_type: str, max_pages: int) -> int:
    if mime_type != "application/pdf":
        return 1

    def _count_sync() -> int:
        document = pymupdf.open(  # type: ignore[no-untyped-call]
            stream=data,
            filetype="pdf",
        )
        try:
            if document.needs_pass:
                raise ValueError("Encrypted PDFs are not supported.")
            return int(document.page_count)
        finally:
            document.close()  # type: ignore[no-untyped-call]

    try:
        page_count = await anyio.to_thread.run_sync(_count_sync)
    except Exception:
        raise AppError(
            "invalid_file",
            "The PDF could not be read.",
            status_code=422,
        ) from None

    if page_count < 1:
        raise AppError("invalid_file", "The PDF has no pages.", status_code=422)
    if page_count > max_pages:
        raise AppError(
            "page_limit_exceeded",
            f"Documents are limited to {max_pages} pages.",
            status_code=422,
            details={"max_pages": max_pages, "page_count": page_count},
        )
    return page_count
