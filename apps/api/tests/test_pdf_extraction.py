"""PDF text extraction tests with fictional documents."""

import pymupdf
import pytest

from app.core.config import Settings
from app.extraction import ExtractionError, PyMuPDFTextExtractor


def make_text_pdf(page_texts: list[str | None]) -> bytes:
    document = pymupdf.open()  # type: ignore[no-untyped-call]
    try:
        for text in page_texts:
            page = document.new_page()  # type: ignore[no-untyped-call]
            if text:
                page.insert_text((72, 72), text, fontsize=12)  # type: ignore[no-untyped-call]
        return bytes(document.tobytes())
    finally:
        document.close()  # type: ignore[no-untyped-call]


def _settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "app_env": "test",
        "max_pages": 25,
        "max_extracted_text_chars": 200_000,
        "pdf_min_text_chars": 20,
    }
    return Settings(**{**defaults, **overrides})  # type: ignore[arg-type]


async def test_extracts_text_per_page() -> None:
    data = make_text_pdf(["Supplier invoice DEMO-1001", "Second page note"])

    extracted = await PyMuPDFTextExtractor(_settings()).extract(data)

    assert extracted.page_count == 2
    assert [page.page_number for page in extracted.pages] == [1, 2]
    assert "DEMO-1001" in extracted.pages[0].text
    assert "Second page note" in extracted.pages[1].text
    assert "DEMO-1001" in extracted.text
    assert extracted.char_count > 0
    assert extracted.is_likely_scanned is False


async def test_blank_pdf_is_likely_scanned() -> None:
    data = make_text_pdf([None])

    extracted = await PyMuPDFTextExtractor(_settings()).extract(data)

    assert extracted.page_count == 1
    assert extracted.char_count == 0
    assert extracted.is_likely_scanned is True


async def test_encrypted_pdf_is_rejected(tmp_path: object) -> None:
    document = pymupdf.open()  # type: ignore[no-untyped-call]
    try:
        page = document.new_page()  # type: ignore[no-untyped-call]
        page.insert_text((72, 72), "Encrypted invoice")  # type: ignore[no-untyped-call]
        path = tmp_path / "encrypted.pdf"  # type: ignore[operator]
        document.save(  # type: ignore[no-untyped-call]
            path,
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            owner_pw="owner-secret",
            user_pw="user-secret",
        )
        data = path.read_bytes()
    finally:
        document.close()  # type: ignore[no-untyped-call]

    with pytest.raises(ExtractionError) as caught:
        await PyMuPDFTextExtractor(_settings()).extract(data)

    assert caught.value.code == "encrypted_pdf"


async def test_corrupt_pdf_is_rejected() -> None:
    data = b"%PDF-1.7\nthis is not a valid pdf body"

    with pytest.raises(ExtractionError) as caught:
        await PyMuPDFTextExtractor(_settings()).extract(data)

    assert caught.value.code == "invalid_pdf"


async def test_non_pdf_bytes_are_rejected() -> None:
    with pytest.raises(ExtractionError) as caught:
        await PyMuPDFTextExtractor(_settings()).extract(b"not a pdf")

    assert caught.value.code == "invalid_pdf"


async def test_page_limit_is_enforced() -> None:
    data = make_text_pdf(["page one", "page two"])
    extractor = PyMuPDFTextExtractor(_settings(max_pages=1))

    with pytest.raises(ExtractionError) as caught:
        await extractor.extract(data)

    assert caught.value.code == "page_limit_exceeded"


async def test_text_limit_is_enforced() -> None:
    data = make_text_pdf(["This invoice text is longer than the limit."])
    extractor = PyMuPDFTextExtractor(_settings(max_extracted_text_chars=10))

    with pytest.raises(ExtractionError) as caught:
        await extractor.extract(data)

    assert caught.value.code == "text_limit_exceeded"


async def test_unicode_text_is_preserved() -> None:
    data = make_text_pdf(["Rechnung über 125,00 EUR"])

    extracted = await PyMuPDFTextExtractor(_settings()).extract(data)

    assert "Rechnung" in extracted.pages[0].text
