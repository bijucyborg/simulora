"""Read plain text and tables from PDF, Word (.docx), Markdown, and text documents."""
from __future__ import annotations

import io
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass

from . import ConnectProblem

DOCUMENT_EXTENSIONS = (".pdf", ".docx", ".md")
MAX_UNPACKED = 50_000_000
MAX_PAGES = 80
MAX_CHARS = 120_000
_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


@dataclass(frozen=True)
class ExtractedDocument:
    pages: list[str]
    truncated: bool = False


def is_document_name(name: str) -> bool:
    return name.lower().endswith(DOCUMENT_EXTENSIONS)


def _extract_pdf(content: bytes) -> ExtractedDocument:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(content))
    total = len(reader.pages)
    pages: list[str] = []
    chars = 0
    truncated = total > MAX_PAGES
    for page in reader.pages[:MAX_PAGES]:
        text = (page.extract_text() or "").strip()
        if chars + len(text) > MAX_CHARS:
            remaining = max(0, MAX_CHARS - chars)
            if remaining:
                pages.append(text[:remaining])
            truncated = True
            break
        pages.append(text)
        chars += len(text)
    return ExtractedDocument(pages=pages, truncated=truncated)


def _docx_paragraph(elem: ET.Element) -> str:
    parts = [node.text for node in elem.iter(f"{_W_NS}t") if node.text]
    return "".join(parts).strip()


def _extract_docx(content: bytes) -> ExtractedDocument:
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        if sum(info.file_size for info in archive.infolist()) > MAX_UNPACKED:
            raise ValueError("Archive too large")
        xml_bytes = archive.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    body = root.find(f"{_W_NS}body")
    if body is None:
        return ExtractedDocument(pages=[])
    lines: list[str] = []
    for child in body:
        if child.tag == f"{_W_NS}p":
            if text := _docx_paragraph(child):
                lines.append(text)
        elif child.tag == f"{_W_NS}tbl":
            for tr in child.findall(f"{_W_NS}tr"):
                cells = [
                    " ".join(t for p in tc.findall(f"{_W_NS}p") if (t := _docx_paragraph(p)))
                    for tc in tr.findall(f"{_W_NS}tc")
                ]
                if any(cells):
                    lines.append(" | ".join(cells))
    full = "\n".join(lines).strip()
    if len(full) > MAX_CHARS:
        return ExtractedDocument(pages=[full[:MAX_CHARS]], truncated=True)
    return ExtractedDocument(pages=[full] if full else [])


def _extract_text(content: bytes) -> ExtractedDocument:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("cp1252")
    text = text.strip()
    if len(text) > MAX_CHARS:
        return ExtractedDocument(pages=[text[:MAX_CHARS]], truncated=True)
    return ExtractedDocument(pages=[text] if text else [])


def extract_document(name: str, content: bytes) -> ExtractedDocument:
    """Extract clean readable text from a PDF, DOCX, Markdown, or plain text file."""
    lower = name.lower()
    try:
        if lower.endswith(".pdf"):
            doc = _extract_pdf(content)
        elif lower.endswith(".docx"):
            doc = _extract_docx(content)
        else:
            doc = _extract_text(content)
    except Exception:  # noqa: BLE001 - many kinds of corruption, one clean message
        raise ConnectProblem(f"{name} could not be read. Check that it is a valid, unencrypted document.") from None
    if not any(p.strip() for p in doc.pages):
        raise ConnectProblem(f"{name} contains no readable text (scanned image-only PDFs are not supported yet).")
    return doc
