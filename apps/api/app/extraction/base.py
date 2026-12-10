"""Document text extraction contract."""

from dataclasses import dataclass
from typing import Protocol

from app.extraction.schemas import InvoiceExtractionV1


@dataclass(frozen=True)
class PageText:
    page_number: int
    text: str


@dataclass(frozen=True)
class ExtractedText:
    pages: tuple[PageText, ...]
    page_count: int
    char_count: int
    is_likely_scanned: bool

    @property
    def text(self) -> str:
        return "\n".join(page.text for page in self.pages)


class ExtractionError(Exception):
    """Safe extraction failure with a stable code."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


class DocumentTextExtractor(Protocol):
    async def extract(self, data: bytes) -> ExtractedText: ...


class InvoiceExtractionProvider(Protocol):
    async def extract(self, text: str, *, page_count: int) -> InvoiceExtractionV1: ...
