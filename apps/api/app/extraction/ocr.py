"""OCR provider contract."""

from dataclasses import dataclass
from typing import Protocol

from app.extraction.base import PageText


@dataclass(frozen=True)
class OCRResult:
    pages: tuple[PageText, ...]
    provider: str
    model: str

    @property
    def page_count(self) -> int:
        return len(self.pages)

    @property
    def text(self) -> str:
        return "\n".join(page.text for page in self.pages)


class OCRProvider(Protocol):
    async def recognize(self, data: bytes, mime_type: str) -> OCRResult: ...
