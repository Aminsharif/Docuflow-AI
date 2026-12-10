"""PyMuPDF-based text extraction for digital PDFs."""

import anyio
import pymupdf

from app.core.config import Settings
from app.extraction.base import (
    ExtractedText,
    ExtractionError,
    PageText,
)


class PyMuPDFTextExtractor:
    """Extract embedded text per page without OCR."""

    def __init__(self, settings: Settings) -> None:
        self._max_pages = settings.max_pages
        self._max_chars = settings.max_extracted_text_chars
        self._min_text_chars = settings.pdf_min_text_chars

    async def extract(self, data: bytes) -> ExtractedText:
        if not data.startswith(b"%PDF-"):
            raise ExtractionError(
                "invalid_pdf",
                "The file is not a readable PDF.",
            )

        try:
            return await anyio.to_thread.run_sync(self._extract_sync, data)
        except ExtractionError:
            raise
        except Exception:
            raise ExtractionError(
                "invalid_pdf",
                "The PDF could not be read.",
            ) from None

    def _extract_sync(self, data: bytes) -> ExtractedText:
        document = pymupdf.open(  # type: ignore[no-untyped-call]
            stream=data,
            filetype="pdf",
        )
        try:
            if document.needs_pass:
                raise ExtractionError(
                    "encrypted_pdf",
                    "Encrypted PDFs are not supported.",
                )

            page_count = int(document.page_count)
            if page_count < 1:
                raise ExtractionError("invalid_pdf", "The PDF has no pages.")
            if page_count > self._max_pages:
                raise ExtractionError(
                    "page_limit_exceeded",
                    f"Documents are limited to {self._max_pages} pages.",
                )

            pages: list[PageText] = []
            char_count = 0
            stripped_chars = 0
            for index in range(page_count):
                page = document.load_page(index)  # type: ignore[no-untyped-call]
                text = page.get_text("text").replace("\r\n", "\n").replace("\r", "\n")
                char_count += len(text)
                stripped_chars += len(text.strip())
                if char_count > self._max_chars:
                    raise ExtractionError(
                        "text_limit_exceeded",
                        f"Extracted text is limited to {self._max_chars} characters.",
                    )
                pages.append(PageText(page_number=index + 1, text=text))

            return ExtractedText(
                pages=tuple(pages),
                page_count=page_count,
                char_count=char_count,
                is_likely_scanned=stripped_chars < self._min_text_chars,
            )
        finally:
            document.close()  # type: ignore[no-untyped-call]
