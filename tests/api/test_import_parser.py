import io
import multiprocessing
import zipfile

import pytest
from docx import Document
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.modules.imports.parser import (
    MAX_CHARACTERS,
    MAX_PAGES,
    MAX_UNITS,
    ExtractError,
    extract_bounded,
    parse_bytes,
)
from app.modules.imports.storage import save_source, source_path


def pdf_bytes(text="synthetic curriculum", *, encrypted=False, pages=1):
    writer = PdfWriter()
    for _ in range(pages):
        page = writer.add_blank_page(width=200, height=200)
        if text:
            font = DictionaryObject(
                {
                    NameObject("/Type"): NameObject("/Font"),
                    NameObject("/Subtype"): NameObject("/Type1"),
                    NameObject("/BaseFont"): NameObject("/Helvetica"),
                }
            )
            page[NameObject("/Resources")] = DictionaryObject(
                {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
            )
            stream = DecodedStreamObject()
            stream.set_data(f"BT /F1 12 Tf 10 100 Td ({text}) Tj ET".encode("ascii"))
            page[NameObject("/Contents")] = writer._add_object(stream)
    if encrypted:
        writer.encrypt("synthetic-test-only-password")
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


@pytest.mark.parametrize("kind", ["txt", "md"])
def test_utf8_sources_keep_chinese_and_line_locations(kind):
    result = parse_bytes("合成测试资料\n必修课程，3学分".encode(), kind)
    assert [item["text"] for item in result.units] == ["合成测试资料", "必修课程，3学分"]
    assert result.units[1]["locator"] == "line:2/part:1"
    assert result.character_count == len("合成测试资料必修课程，3学分")


def test_docx_extracts_paragraph_and_table_with_locations():
    document = Document()
    document.add_paragraph("合成方案，非正式培养资料")
    cells = document.add_table(rows=1, cols=2).rows[0].cells
    cells[0].text, cells[1].text = "课程A", "3学分"
    output = io.BytesIO()
    document.save(output)
    result = parse_bytes(output.getvalue(), "docx")
    assert result.units[0]["text"] == "合成方案，非正式培养资料"
    assert "课程A" in result.units[1]["text"] and "3学分" in result.units[1]["text"]
    assert result.units[1]["locator"] == "table:2/row:1/part:1"


def test_pdf_extracts_real_page_text():
    result = parse_bytes(pdf_bytes(), "pdf")
    assert "synthetic curriculum" in result.units[0]["text"]
    assert result.units[0]["locator"] == "page:1/part:1"


@pytest.mark.parametrize(
    ("raw", "kind", "code"),
    [
        (b"damaged", "pdf", "invalid_file"),
        (b"damaged", "docx", "invalid_file"),
        (b"\xff", "txt", "invalid_file"),
        (b"\x00", "txt", "invalid_text"),
        (b"   \n", "txt", "empty_document"),
        (b"x" * (MAX_CHARACTERS + 1), "txt", "text_limit"),
        (b"x\n" * (MAX_UNITS + 1), "md", "unit_limit"),
    ],
    ids=[
        "broken-pdf",
        "broken-docx",
        "invalid-utf8",
        "control-byte",
        "empty",
        "text-limit",
        "unit-limit",
    ],
)
def test_invalid_or_excessive_content_has_explicit_failure(raw, kind, code):
    with pytest.raises(ExtractError, match=code):
        parse_bytes(raw, kind)


def test_pdf_blank_page_and_encryption_not_silent_success():
    with pytest.raises(ExtractError, match="pdf_page_needs_review"):
        parse_bytes(pdf_bytes(text=""), "pdf")
    with pytest.raises(ExtractError, match="encrypted_pdf"):
        parse_bytes(pdf_bytes(encrypted=True), "pdf")
    with pytest.raises(ExtractError, match="page_limit"):
        parse_bytes(pdf_bytes(text="", pages=MAX_PAGES + 1), "pdf")


def test_docx_archive_expansion_is_bounded():
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", b"x" * (33 * 1024**2))
    with pytest.raises(ExtractError, match="docx_size_limit"):
        parse_bytes(output.getvalue(), "docx")


def test_long_text_is_split_without_truncation():
    text = "课程" * 3000
    result = parse_bytes(text.encode(), "txt")
    assert len(result.units) == 2
    assert "".join(unit["text"] for unit in result.units) == text


def test_storage_is_content_addressed_and_rejects_traversal(tmp_path):
    first = save_source(tmp_path, b"synthetic")
    assert save_source(tmp_path, b"synthetic") == first
    assert source_path(tmp_path, first).read_bytes() == b"synthetic"
    assert len(list((tmp_path / "sources").rglob("*"))) == 2
    with pytest.raises(ValueError):
        source_path(tmp_path, "../../outside")


def test_parser_process_detects_source_tampering(tmp_path):
    digest = save_source(tmp_path, b"synthetic")
    path = source_path(tmp_path, digest)
    path.write_bytes(b"changed")
    with pytest.raises(ExtractError, match="source_integrity_error"):
        extract_bounded(path, "txt", digest)


def test_parser_timeout_terminates_child(tmp_path):
    digest = save_source(tmp_path, b"synthetic")
    before = {process.pid for process in multiprocessing.active_children()}
    with pytest.raises(ExtractError, match="parse_timeout"):
        extract_bounded(source_path(tmp_path, digest), "txt", digest, timeout=0)
    assert not ({process.pid for process in multiprocessing.active_children()} - before)
