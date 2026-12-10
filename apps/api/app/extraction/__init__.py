"""Text, OCR and AI extraction contracts and adapters."""

from app.extraction.base import (
    DocumentTextExtractor,
    ExtractedText,
    ExtractionError,
    InvoiceExtractionProvider,
    PageText,
)
from app.extraction.errors import ProviderError, ProviderNotConfiguredError
from app.extraction.ocr import OCRProvider, OCRResult
from app.extraction.openai_providers import (
    OpenAIInvoiceExtractionProvider,
    OpenAIVisionOCRProvider,
)
from app.extraction.pdf import PyMuPDFTextExtractor
from app.extraction.schemas import (
    SCHEMA_VERSION,
    DocumentType,
    ExtractionMetadataV1,
    InvoiceExtractionV1,
    InvoiceLineItemV1,
    InvoicePayloadV1,
    VendorV1,
)

__all__ = [
    "SCHEMA_VERSION",
    "DocumentTextExtractor",
    "DocumentType",
    "ExtractedText",
    "ExtractionError",
    "ExtractionMetadataV1",
    "InvoiceExtractionProvider",
    "InvoiceExtractionV1",
    "InvoiceLineItemV1",
    "InvoicePayloadV1",
    "OCRProvider",
    "OCRResult",
    "OpenAIInvoiceExtractionProvider",
    "OpenAIVisionOCRProvider",
    "PageText",
    "ProviderError",
    "ProviderNotConfiguredError",
    "PyMuPDFTextExtractor",
    "VendorV1",
]
