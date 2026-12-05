"""Read local PDF text and table geometry with one-based source locators."""

from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO

import pdfplumber
import pymupdf


@dataclass
class Table:
    number: int
    bounds: tuple
    rows: list


@dataclass
class Page:
    number: int
    text: str
    tables: list[Table]


@dataclass
class PDF:
    document_id: str
    pages: list[Page]
    issues: list[dict]

    def page(self, number):
        if not 1 <= number <= len(self.pages):
            raise ValueError(f"expected page {number} is absent")
        return self.pages[number - 1]


def parse_pdf(path, document_id, expected_sha256):
    data = path.read_bytes()
    if sha256(data).hexdigest() != expected_sha256:
        raise ValueError("PDF checksum differs from the manifest")
    pages, issues = [], []
    with pymupdf.open(stream=data, filetype="pdf") as text_pdf, pdfplumber.open(BytesIO(data)) as table_pdf:
        if text_pdf.needs_pass or not len(text_pdf) or len(text_pdf) != len(table_pdf.pages):
            raise ValueError("encrypted, empty or inconsistent PDF")
        for number, (text_page, table_page) in enumerate(zip(text_pdf, table_pdf.pages, strict=True), 1):
            text = ""
            tables = []
            try:
                text = text_page.get_text()
                if not text.strip():
                    issues.append({"page": number, "code": "empty_text", "detail": "No text layer extracted"})
            except Exception as exc:
                issues.append({"page": number, "code": "text_failure", "detail": str(exc)})
            try:
                for index, table in enumerate(table_page.find_tables(), 1):
                    tables.append(Table(index, tuple(round(value, 3) for value in table.bbox), table.extract()))
            except Exception as exc:
                issues.append({"page": number, "code": "table_failure", "detail": str(exc)})
            pages.append(Page(number, text, tables))
    return PDF(document_id, pages, issues)
