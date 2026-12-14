import hashlib
import io
import logging
import multiprocessing
import zipfile
from dataclasses import dataclass
from pathlib import Path

from app.modules.imports.storage import MAX_FILE_BYTES

PARSER_REVISION = "source-text-v1"
PDF_REVISION = "plan-pdf-v2"


def parser_revision(file_kind: str) -> str:
    return PDF_REVISION if file_kind == "pdf" else PARSER_REVISION


MAX_CHARACTERS = 200_000
MAX_PAGES = 200
MAX_UNIT_CHARACTERS = 4000
MAX_UNITS = 2000


class ExtractError(Exception):
    """A public, bounded error code; never include parser exceptions or file contents."""


@dataclass(frozen=True)
class Extracted:
    units: list[dict[str, str]]
    character_count: int


def parse_bytes(raw: bytes, file_kind: str) -> Extracted:
    units: list[dict[str, str]] = []
    character_count = 0

    def add(locator: str, text: str) -> None:
        nonlocal character_count
        text = text.replace("\x00", "").strip()
        if not text:
            return
        character_count += len(text)
        if character_count > MAX_CHARACTERS:
            raise ExtractError("text_limit")
        for index in range(0, len(text), MAX_UNIT_CHARACTERS):
            if len(units) >= MAX_UNITS:
                raise ExtractError("unit_limit")
            units.append(
                {
                    "locator": f"{locator}/part:{index // MAX_UNIT_CHARACTERS + 1}",
                    "text": text[index : index + MAX_UNIT_CHARACTERS],
                }
            )

    try:
        if file_kind in {"txt", "md"}:
            text = raw.decode("utf-8-sig")
            if any(ord(char) < 32 and char not in "\n\r\t" for char in text):
                raise ExtractError("invalid_text")
            for index, paragraph in enumerate(text.splitlines(), 1):
                add(f"line:{index}", paragraph)
        elif file_kind == "pdf":
            from pypdf import PdfReader

            from app.modules.imports.plan_pdf import LayoutError, read_page

            logging.getLogger("pypdf").disabled = True
            if not raw.startswith(b"%PDF-"):
                raise ExtractError("invalid_file")
            reader = PdfReader(io.BytesIO(raw))
            if reader.is_encrypted:
                raise ExtractError("encrypted_pdf")
            if len(reader.pages) > MAX_PAGES:
                raise ExtractError("page_limit")
            plan = None
            for index, page in enumerate(reader.pages, 1):
                try:
                    text, plan = read_page(page, plan)
                except LayoutError:
                    raise ExtractError("pdf_layout_needs_review") from None
                # Do not silently mark a partially scanned document as fully extracted.
                if not text.strip():
                    raise ExtractError("pdf_page_needs_review")
                add(f"page:{index}", text)
        elif file_kind == "docx":
            from docx import Document
            from docx.table import Table
            from docx.text.paragraph import Paragraph

            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                entries = archive.infolist()
                if len(entries) > 1500 or sum(item.file_size for item in entries) > 32 * 1024**2:
                    raise ExtractError("docx_size_limit")
            document = Document(io.BytesIO(raw))
            for index, block in enumerate(document.iter_inner_content(), 1):
                if isinstance(block, Paragraph):
                    add(f"block:{index}", block.text)
                elif isinstance(block, Table):
                    for row_index, row in enumerate(block.rows, 1):
                        if not any(cell.text.strip() for cell in row.cells):
                            continue
                        add(
                            f"table:{index}/row:{row_index}",
                            " | ".join(
                                f"column {column}: {cell.text}"
                                for column, cell in enumerate(row.cells, 1)
                            ),
                        )
        else:
            raise ExtractError("unsupported_format")
    except ExtractError:
        raise
    except Exception:
        raise ExtractError("invalid_file") from None
    if not units:
        raise ExtractError("empty_document")
    return Extracted(units, character_count)


def _extract_child(connection, path: Path, kind: str, expected_digest: str) -> None:
    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_FILE_BYTES + 1)
        if len(raw) > MAX_FILE_BYTES or hashlib.sha256(raw).hexdigest() != expected_digest:
            raise ExtractError("source_integrity_error")
        result = parse_bytes(raw, kind)
        connection.send(("ok", result))
    except ExtractError as exc:
        connection.send(("error", str(exc)))
    except OSError:
        connection.send(("error", "source_unavailable"))
    except Exception:
        connection.send(("error", "parser_error"))
    finally:
        connection.close()


def extract_bounded(path: Path, kind: str, digest: str, timeout: float = 20) -> Extracted:
    """Use a spawn process so a timed-out parser can actually be terminated on Windows."""
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(target=_extract_child, args=(sender, path, kind, digest), daemon=True)
    try:
        process.start()
        sender.close()
        if not receiver.poll(timeout):
            raise ExtractError("parse_timeout")
        try:
            state, value = receiver.recv()
        except EOFError:
            raise ExtractError("parser_error") from None
        if state != "ok":
            raise ExtractError(value)
        return value
    finally:
        sender.close()
        receiver.close()
        if process.pid is not None:
            process.join(timeout=1)
            if process.is_alive():
                process.terminate()
                process.join(timeout=3)
