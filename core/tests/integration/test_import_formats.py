"""Five import formats, validation, secret rejection and deterministic source chunking (Step 05)."""

from __future__ import annotations

import io
import zipfile
from itertools import pairwise

import pytest

from app import importers
from app.documents import DocumentService
from app.errors import (
    DocumentTooLargeError,
    SecretDetectedError,
    UnsupportedFormatError,
)
from app.importers import CHUNK_TARGET_CHARS, ParsedDocument, chunk_text, extract_document

DOCX_MEDIA = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def make_pdf(text: str = "Dushu PDF import works") -> bytes:
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>"
        ),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{index} 0 obj\n".encode())
        out.extend(body)
        out.extend(b"\nendobj\n")
    xref = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        out.extend(f"{offset:010d} 00000 n \n".encode())
    out.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return bytes(out)


def make_docx(paragraphs: list[str]) -> bytes:
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>" for text in paragraphs)
    document = (
        f'<?xml version="1.0" encoding="UTF-8"?>'
        f'<w:document xmlns:w="{ns}"><w:body>{body}</w:body></w:document>'
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", document)
    return buffer.getvalue()


def _import(service, uid, dataset_id, filename, media_type, data):
    return service.import_document(
        uid, dataset_id, filename=filename, media_type=media_type, data=data
    )


@pytest.mark.parametrize(
    ("filename", "media_type", "data", "expected"),
    [
        ("alpha.txt", "text/plain", "文本资料第一段。\n\n第二段。".encode(), "文本资料第一段。"),
        ("alpha.md", "text/markdown", b"# Title\n\nMarkdown body", "Markdown body"),
        ("alpha.note", "text/note", "手动笔记内容".encode(), "手动笔记内容"),
        ("alpha.pdf", "application/pdf", make_pdf(), "Dushu PDF import works"),
        (
            "alpha.docx",
            DOCX_MEDIA,
            make_docx(["第一段", "第二段"]),
            "第一段",
        ),
    ],
)
def test_all_five_formats_import_to_ready_with_chunks(
    store, owner, project, dataset, tmp_path, filename, media_type, data, expected
):
    service = DocumentService(store, data_dir=tmp_path / "space-data")
    uid = owner["user"].id
    submission = service.import_document(
        uid, dataset.id, filename=filename, media_type=media_type, data=data, data_class="L1"
    )
    assert submission.duplicate is False
    service.process_pending()
    detail = service.get_document(uid, submission.document["id"])
    assert detail["status"] == "ready"
    version = detail["versions"][0]
    assert version["content_hash"] == submission.version["content_hash"]
    chunks = version["chunks"]
    assert chunks
    parsed = extract_document(filename, media_type, data)
    assert expected in parsed.text
    for chunk in chunks:
        assert chunk["document_id"] == detail["id"]
        assert chunk["version"] == 1
        assert 0 <= chunk["start_offset"] < chunk["end_offset"] <= len(parsed.text)
        assert (
            service.read_chunk_source(uid, chunk["id"])
            == parsed.text[chunk["start_offset"] : chunk["end_offset"]]
        )
    if filename.endswith(".pdf"):
        assert all(chunk["page_start"] == 1 and chunk["page_end"] == 1 for chunk in chunks)
    if filename.endswith(".docx"):
        assert "第一段" in parsed.text and "第二段" in parsed.text


def test_markdown_and_note_text_are_normalized_and_utf8_bom_removed():
    parsed = extract_document("a.md", "text/markdown", "\ufeff# 标题\r\n\r\n正文".encode())
    assert parsed.text == "# 标题\n\n正文"
    assert parsed.media_type == "text/markdown"


def test_invalid_or_unsupported_files_are_rejected_actionably():
    with pytest.raises(UnsupportedFormatError):
        extract_document("malware.exe", None, b"data")
    with pytest.raises(UnsupportedFormatError):
        extract_document("bad.txt", "text/plain", b"\xff\xfe\x00\x01")
    with pytest.raises(UnsupportedFormatError):
        extract_document("empty.txt", "text/plain", b"   \n\n")
    with pytest.raises(UnsupportedFormatError):
        extract_document("empty.txt", "text/plain", b"")
    with pytest.raises(UnsupportedFormatError):
        extract_document("wrong.pdf", "text/plain", make_pdf())
    with pytest.raises(UnsupportedFormatError):
        extract_document("broken.pdf", "application/pdf", b"%PDF-not-really")
    with pytest.raises(UnsupportedFormatError):
        extract_document("broken.docx", None, b"not a zip")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("other.xml", "<x/>")
    with pytest.raises(UnsupportedFormatError):
        extract_document("missing.docx", None, buffer.getvalue())


def test_encrypted_pdf_is_rejected():
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.encrypt("secret-pass")
    buffer = io.BytesIO()
    writer.write(buffer)
    with pytest.raises(UnsupportedFormatError):
        extract_document("locked.pdf", "application/pdf", buffer.getvalue())


def test_oversized_document_is_rejected(monkeypatch):
    monkeypatch.setattr(importers, "MAX_DOCUMENT_BYTES", 16)
    with pytest.raises(DocumentTooLargeError):
        extract_document("big.txt", "text/plain", b"a" * 32)


def test_prohibited_secret_patterns_are_detected_without_echoing_secret():
    cases = [
        "password: hunter2",
        "-----BEGIN OPENSSH PRIVATE KEY-----",
        "AKIAIOSFODNN7EXAMPLE",
        "ghp_" + "a" * 30,
        "sk-" + "b" * 24,
        "recovery codes: ABCD-EFGH-IJKL-MNOP",
    ]
    for text in cases:
        with pytest.raises(SecretDetectedError) as exc:
            importers.reject_prohibited_secrets(text)
        assert "password: hunter2" not in exc.value.message
        assert "ABCD-EFGH" not in exc.value.message


def test_chunking_is_deterministic_bounded_and_exact_offsets():
    long_paragraph = "长段落内容 " * 500
    text = "第一段短内容。\n\n" + long_paragraph.strip() + "\n\n结尾段落。"
    parsed = ParsedDocument(text=text, media_type="text/plain")
    first = chunk_text(parsed)
    second = chunk_text(parsed)
    assert first == second
    assert len(first) > 1
    for index, span in enumerate(first):
        assert span.index == index
        piece = text[span.start : span.end]
        assert piece == piece.strip() and piece
        assert len(piece) <= CHUNK_TARGET_CHARS
    # Chunks are ordered and non-overlapping; trimming whitespace only removes separators.
    for left, right in pairwise(first):
        assert left.end <= right.start
        assert text[left.end : right.start].strip() == ""
