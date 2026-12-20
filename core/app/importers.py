"""Format parsing, prohibited-secret detection and deterministic source chunking (Step 05)."""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree

from app.errors import DocumentTooLargeError, SecretDetectedError, UnsupportedFormatError

MAX_DOCUMENT_BYTES = 20 * 1024 * 1024
CHUNK_TARGET_CHARS = 800
MAX_CHUNK_CHARS = 1200

TXT_TYPES = {"text/plain", "txt"}
MARKDOWN_TYPES = {"text/markdown", "text/x-markdown", "md", "markdown"}
PDF_TYPES = {"application/pdf", "pdf"}
DOCX_TYPES = {
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "docx",
}
NOTE_TYPES = {"text/note", "note"}

EXTENSION_TYPES = {
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}

SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("aws_access_key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("github_token", re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}")),
    ("api_key", re.compile(r"sk-[A-Za-z0-9]{20,}")),
    (
        "password_assignment",
        re.compile(r"(?i)\b(?:password|passwd|pwd|secret|token)\s*[:=]\s*\S+"),
    ),
    (
        "recovery_code",
        re.compile(
            r"(?i)(?:recovery\s*codes?|\u6062\u590d\u7801)\s*[:=]?\s*"
            r"\S{4,}(?:[\s,;-]+\S{4,})+"
        ),
    ),
)
DOCX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MEDIA_BY_TYPE = {
    **dict.fromkeys(TXT_TYPES, "text/plain"),
    **dict.fromkeys(MARKDOWN_TYPES, "text/markdown"),
    **dict.fromkeys(PDF_TYPES, "application/pdf"),
    **dict.fromkeys(DOCX_TYPES, DOCX_MEDIA_TYPE),
    **dict.fromkeys(NOTE_TYPES, "text/note"),
}
ALLOWED_MEDIA_TYPES = frozenset(MEDIA_BY_TYPE.values())


@dataclass(frozen=True)
class ParsedDocument:
    text: str
    media_type: str
    page_spans: tuple[tuple[int, int, int], ...] = ()


@dataclass(frozen=True)
class ChunkSpan:
    index: int
    start: int
    end: int
    page_start: int | None
    page_end: int | None


def normalize_media_type(filename: str, media_type: str | None) -> str:
    suffix = Path(filename or "").suffix.lower()
    raw = (media_type or "").strip().lower()
    if raw and raw != "application/octet-stream":
        canonical = MEDIA_BY_TYPE.get(raw)
        if canonical is None:
            raise UnsupportedFormatError(
                "unsupported document format; allowed: TXT, Markdown, PDF, DOCX, note"
            )
        markdown_alias = suffix in {".md", ".markdown"} and canonical == "text/markdown"
        note_alias = suffix == ".txt" and canonical == "text/note"
        if (
            suffix in EXTENSION_TYPES
            and EXTENSION_TYPES[suffix] != canonical
            and not markdown_alias
            and not note_alias
        ):
            raise UnsupportedFormatError("file extension does not match media type")
        return canonical
    inferred = EXTENSION_TYPES.get(suffix)
    if inferred is None:
        raise UnsupportedFormatError(
            "unsupported document format; allowed: TXT, Markdown, PDF, DOCX, note"
        )
    return inferred


def _decode_text(data: bytes) -> str:
    if b"\x00" in data[:4096]:
        raise UnsupportedFormatError("binary content is not valid UTF-8 text")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise UnsupportedFormatError("text must be valid UTF-8") from exc


def _normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _extract_pdf(data: bytes) -> ParsedDocument:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as exc:  # parser errors vary by pypdf release
        raise UnsupportedFormatError("PDF file is corrupt or unreadable") from exc
    if getattr(reader, "is_encrypted", False):
        raise UnsupportedFormatError("encrypted PDF is not supported; remove the password first")
    parts: list[str] = []
    spans: list[tuple[int, int, int]] = []
    offset = 0
    for number, page in enumerate(reader.pages, start=1):
        try:
            page_text = page.extract_text() or ""
        except Exception as exc:
            raise UnsupportedFormatError("PDF page text extraction failed") from exc
        page_text = _normalize_newlines(page_text).strip()
        if not page_text:
            continue
        if parts:
            parts.append("\n\n")
            offset += 2
        start = offset
        parts.append(page_text)
        offset += len(page_text)
        spans.append((number, start, offset))
    return ParsedDocument(
        text="".join(parts), media_type="application/pdf", page_spans=tuple(spans)
    )


W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _extract_docx(data: bytes) -> ParsedDocument:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            try:
                info = archive.getinfo("word/document.xml")
            except KeyError as exc:
                raise UnsupportedFormatError("DOCX file is missing word/document.xml") from exc
            if info.file_size > MAX_DOCUMENT_BYTES * 4:
                raise UnsupportedFormatError("DOCX document.xml is too large to parse safely")
            xml = archive.read(info)
    except UnsupportedFormatError:
        raise
    except (zipfile.BadZipFile, OSError) as exc:
        raise UnsupportedFormatError("DOCX file is corrupt or unreadable") from exc
    upper_xml = xml[:4096].upper()
    if b"<!DOCTYPE" in upper_xml or b"<!ENTITY" in upper_xml:
        raise UnsupportedFormatError("DOCX document.xml must not declare entities")
    try:
        root = ElementTree.fromstring(xml)  # noqa: S314 - DTD/entity declarations rejected above
    except ElementTree.ParseError as exc:
        raise UnsupportedFormatError("DOCX document.xml is invalid XML") from exc
    paragraphs: list[str] = []
    body = root.find(f"{W_NS}body")
    container = body if body is not None else root
    for paragraph in container.iter(f"{W_NS}p"):
        pieces: list[str] = []
        for node in paragraph.iter():
            if node.tag == f"{W_NS}t" and node.text:
                pieces.append(node.text)
            elif node.tag == f"{W_NS}tab":
                pieces.append("\t")
            elif node.tag in {f"{W_NS}br", f"{W_NS}cr"}:
                pieces.append("\n")
        text = "".join(pieces).strip()
        if text:
            paragraphs.append(text)
    return ParsedDocument(
        text="\n\n".join(paragraphs),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


def extract_document(filename: str, media_type: str | None, data: bytes) -> ParsedDocument:
    if not data:
        raise UnsupportedFormatError("document is empty")
    if len(data) > MAX_DOCUMENT_BYTES:
        raise DocumentTooLargeError("document exceeds the 20 MB import limit")
    canonical = normalize_media_type(filename, media_type)
    if canonical in {"text/plain", "text/markdown", "text/note"}:
        text = _normalize_newlines(_decode_text(data))
        if not text.strip():
            raise UnsupportedFormatError("document contains no readable text")
        return ParsedDocument(text=text, media_type=canonical)
    if canonical == "application/pdf":
        parsed = _extract_pdf(data)
        if not parsed.text.strip():
            raise UnsupportedFormatError("PDF contains no extractable text")
        return parsed
    parsed = _extract_docx(data)
    if not parsed.text.strip():
        raise UnsupportedFormatError("DOCX contains no readable text")
    return parsed


def detect_secret(text: str) -> str | None:
    for category, pattern in SECRET_PATTERNS:
        if pattern.search(text):
            return category
    return None


def reject_prohibited_secrets(text: str) -> None:
    category = detect_secret(text)
    if category is not None:
        raise SecretDetectedError(
            f"prohibited credential material detected ({category}); remove passwords, "
            "private keys, tokens and recovery codes before importing"
        )


def _paragraph_spans(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    start = 0
    for match in re.finditer(r"\n[ \t]*\n+", text):
        _append_trimmed(text, start, match.start(), spans)
        start = match.end()
    _append_trimmed(text, start, len(text), spans)
    return spans


def _append_trimmed(text: str, start: int, end: int, spans: list[tuple[int, int]]) -> None:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    if start < end:
        spans.append((start, end))


def _hard_split(text: str, start: int, end: int) -> list[tuple[int, int]]:
    pieces: list[tuple[int, int]] = []
    position = start
    while position < end:
        stop = min(position + CHUNK_TARGET_CHARS, end)
        if stop < end:
            window = text[position + CHUNK_TARGET_CHARS // 2 : stop]
            whitespace = max(window.rfind(" "), window.rfind("\n"), window.rfind("\t"))
            if whitespace > 0:
                stop = position + CHUNK_TARGET_CHARS // 2 + whitespace + 1
        piece = (position, stop)
        _append_trimmed(text, piece[0], piece[1], pieces)
        position = stop
    return pieces


def _page_range(
    spans: tuple[tuple[int, int, int], ...], start: int, end: int
) -> tuple[int | None, int | None]:
    if not spans:
        return None, None
    pages = [page for page, page_start, page_end in spans if page_start < end and page_end > start]
    if not pages:
        return None, None
    return min(pages), max(pages)


def chunk_text(parsed: ParsedDocument) -> list[ChunkSpan]:
    text = parsed.text
    units: list[tuple[int, int]] = []
    for start, end in _paragraph_spans(text):
        if end - start > CHUNK_TARGET_CHARS:
            units.extend(_hard_split(text, start, end))
        else:
            units.append((start, end))
    raw_chunks: list[tuple[int, int]] = []
    index = 0
    while index < len(units):
        start, end = units[index]
        cursor = index + 1
        while cursor < len(units):
            candidate_end = units[cursor][1]
            if (
                candidate_end - start > CHUNK_TARGET_CHARS
                or candidate_end - start > MAX_CHUNK_CHARS
            ):
                break
            end = candidate_end
            cursor += 1
        raw_chunks.append((start, end))
        index = cursor
    chunks: list[ChunkSpan] = []
    for chunk_index, (start, end) in enumerate(raw_chunks):
        page_start, page_end = _page_range(parsed.page_spans, start, end)
        chunks.append(
            ChunkSpan(
                index=chunk_index,
                start=start,
                end=end,
                page_start=page_start,
                page_end=page_end,
            )
        )
    return chunks


__all__ = [
    "ALLOWED_MEDIA_TYPES",
    "CHUNK_TARGET_CHARS",
    "MAX_DOCUMENT_BYTES",
    "ChunkSpan",
    "ParsedDocument",
    "chunk_text",
    "detect_secret",
    "extract_document",
    "normalize_media_type",
    "reject_prohibited_secrets",
]
