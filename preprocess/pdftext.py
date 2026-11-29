"""PDF → 쪽별 텍스트."""

from __future__ import annotations

from pathlib import Path


def pages(pdf_path: Path) -> list[str]:
    import pdfplumber

    with pdfplumber.open(str(pdf_path)) as pdf:
        return [page.extract_text() or "" for page in pdf.pages]
