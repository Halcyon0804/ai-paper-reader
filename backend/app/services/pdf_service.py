import hashlib
import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import pymupdf
from fastapi import UploadFile
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import PROJECT_ROOT
from app.db.models import Document, Page
from app.errors import (
    DocumentStorageError,
    InvalidPDFError,
    PDFEncryptedError,
    PDFTooLargeError,
)
from app.services.chunking import ChunkingService, PageAwareChunker


@dataclass(frozen=True)
class ParsedPage:
    pdf_page_number: int
    page_label: str | None
    text: str
    has_text: bool
    char_count: int


@dataclass(frozen=True)
class ParsedPDF:
    title: str
    page_count: int
    text_page_count: int
    parse_status: str
    pages: list[ParsedPage]


@dataclass(frozen=True)
class TextBlock:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str


class PDFParser:
    """Extract page text in reading order.

    ``page.get_text("text", sort=True)`` orders spans by their vertical position,
    so on a two-column paper the left column, the right column and figure labels
    that share a visual line are merged into one line.  A clean browser selection of
    a single column then no longer appears on the page, which breaks selected-text
    verification.  The parser therefore rebuilds the reading order from text blocks
    with a recursive XY-cut before it is stored.
    """

    min_gap = 12.0
    max_depth = 8

    def __init__(self, *, min_page_text_chars: int = 20) -> None:
        self.min_page_text_chars = max(1, min_page_text_chars)

    def parse(self, path: Path, *, fallback_title: str) -> ParsedPDF:
        try:
            pdf = pymupdf.open(path)
        except Exception as exc:
            raise InvalidPDFError() from exc

        try:
            if not pdf.is_pdf:
                raise InvalidPDFError()
            if pdf.needs_pass:
                raise PDFEncryptedError()

            metadata = pdf.metadata or {}
            title = self._clean_title(metadata.get("title")) or fallback_title
            pages: list[ParsedPage] = []
            for index, page in enumerate(pdf):
                text = self._normalize_text(self._page_text(page))
                char_count = len(re.sub(r"\s+", "", text))
                pages.append(
                    ParsedPage(
                        pdf_page_number=index + 1,
                        page_label=page.get_label() or None,
                        text=text,
                        has_text=char_count >= self.min_page_text_chars,
                        char_count=char_count,
                    )
                )

            text_page_count = sum(page.has_text for page in pages)
            parse_status = "parsed" if text_page_count else "requires_ocr"
            return ParsedPDF(
                title=title[:500],
                page_count=pdf.page_count,
                text_page_count=text_page_count,
                parse_status=parse_status,
                pages=pages,
            )
        except (InvalidPDFError, PDFEncryptedError):
            raise
        except Exception as exc:
            raise InvalidPDFError("The PDF could not be parsed safely.") from exc
        finally:
            pdf.close()

    @staticmethod
    def _normalize_text(text: str) -> str:
        text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
        lines = [line.rstrip() for line in text.split("\n")]
        normalized = "\n".join(lines)
        return re.sub(r"\n{3,}", "\n\n", normalized).strip()

    def _page_text(self, page: "pymupdf.Page") -> str:
        blocks = [
            TextBlock(x0, y0, x1, y1, text)
            for x0, y0, x1, y1, text, _number, block_type in page.get_text("blocks")
            if block_type == 0 and text.strip()
        ]
        if not blocks:
            return page.get_text("text", sort=True)
        return "\n".join(block.text.strip("\n") for block in self._reading_order(blocks))

    @classmethod
    def _reading_order(
        cls, blocks: list[TextBlock], *, depth: int = 0
    ) -> list[TextBlock]:
        if len(blocks) <= 1 or depth >= cls.max_depth:
            return cls._sort_blocks(blocks)

        for axis in ("x", "y"):
            split = cls._widest_gap(blocks, axis)
            if split is None:
                continue
            if axis == "x":
                before = [block for block in blocks if block.x1 <= split]
                after = [block for block in blocks if block.x0 >= split]
            else:
                before = [block for block in blocks if block.y1 <= split]
                after = [block for block in blocks if block.y0 >= split]
            if not before or not after or len(before) + len(after) != len(blocks):
                continue
            return cls._reading_order(before, depth=depth + 1) + cls._reading_order(
                after, depth=depth + 1
            )
        return cls._sort_blocks(blocks)

    @classmethod
    def _widest_gap(cls, blocks: list[TextBlock], axis: str) -> float | None:
        start_attr = f"{axis}0"
        end_attr = f"{axis}1"
        edges = sorted(
            {getattr(block, start_attr) for block in blocks}
            | {getattr(block, end_attr) for block in blocks}
        )
        best: tuple[float, float] | None = None
        for low, high in zip(edges, edges[1:]):
            width = high - low
            if width < cls.min_gap or (best is not None and width <= best[1]):
                continue
            if all(
                getattr(block, end_attr) <= low or getattr(block, start_attr) >= high
                for block in blocks
            ):
                best = ((low + high) / 2, width)
        return best[0] if best is not None else None

    @staticmethod
    def _sort_blocks(blocks: list[TextBlock]) -> list[TextBlock]:
        return sorted(
            blocks, key=lambda block: (round(block.y0, 1), round(block.x0, 1))
        )

    @staticmethod
    def _clean_title(value: object) -> str:
        if not isinstance(value, str):
            return ""
        return " ".join(value.split())


class PDFDocumentService:
    chunk_size = 1024 * 1024

    def __init__(
        self,
        *,
        storage_dir: Path,
        max_size_bytes: int,
        min_page_text_chars: int,
        chunker: PageAwareChunker | None = None,
    ) -> None:
        self.storage_dir = storage_dir
        self.max_size_bytes = max_size_bytes
        self.parser = PDFParser(min_page_text_chars=min_page_text_chars)
        self.chunking = ChunkingService(chunker or PageAwareChunker())

    async def store_upload(self, upload: UploadFile, session: Session) -> Document:
        original_filename = self._safe_filename(upload.filename)
        if Path(original_filename).suffix.lower() != ".pdf":
            raise InvalidPDFError("Only files with a .pdf extension are accepted.")

        self.storage_dir.mkdir(parents=True, exist_ok=True)
        document_id = str(uuid4())
        stored_filename = f"{document_id}.pdf"
        final_path = self.storage_dir / stored_filename
        temporary_path = self.storage_dir / f".{document_id}.upload"
        digest = hashlib.sha256()
        header = bytearray()
        total_size = 0

        try:
            with temporary_path.open("wb") as output:
                while chunk := await upload.read(self.chunk_size):
                    total_size += len(chunk)
                    if total_size > self.max_size_bytes:
                        raise PDFTooLargeError(
                            f"The uploaded PDF exceeds the {self.max_size_bytes // (1024 * 1024)} MB limit."
                        )
                    if len(header) < 1024:
                        header.extend(chunk[: 1024 - len(header)])
                    digest.update(chunk)
                    output.write(chunk)

            if total_size == 0 or b"%PDF-" not in header:
                raise InvalidPDFError()

            os.replace(temporary_path, final_path)
            parsed = self.parser.parse(
                final_path, fallback_title=Path(original_filename).stem
            )
            document = Document(
                id=document_id,
                filename=stored_filename,
                original_filename=original_filename,
                title=parsed.title,
                file_path=self._stored_path(final_path),
                file_size_bytes=total_size,
                sha256=digest.hexdigest(),
                page_count=parsed.page_count,
                text_page_count=parsed.text_page_count,
                parse_status=parsed.parse_status,
                pages=[
                    Page(
                        pdf_page_number=page.pdf_page_number,
                        page_label=page.page_label,
                        text=page.text,
                        has_text=page.has_text,
                        char_count=page.char_count,
                    )
                    for page in parsed.pages
                ],
            )
            session.add(document)
            session.flush()
            session.add_all(self.chunking.build_models(document_id, document.pages))
            session.commit()
            session.refresh(document)
            return document
        except (InvalidPDFError, PDFTooLargeError, PDFEncryptedError):
            session.rollback()
            self._remove_if_exists(final_path)
            raise
        except (OSError, SQLAlchemyError) as exc:
            session.rollback()
            self._remove_if_exists(final_path)
            raise DocumentStorageError() from exc
        finally:
            self._remove_if_exists(temporary_path)

    def resolve_document_path(self, document: Document) -> Path:
        stored_path = Path(document.file_path)
        if not stored_path.is_absolute():
            stored_path = PROJECT_ROOT / stored_path
        resolved_path = stored_path.resolve()
        storage_root = self.storage_dir.resolve()
        try:
            resolved_path.relative_to(storage_root)
        except ValueError as exc:
            raise DocumentStorageError(
                "The stored PDF path is outside the configured paper library."
            ) from exc
        if resolved_path.suffix.lower() != ".pdf" or not resolved_path.is_file():
            raise DocumentStorageError("The stored PDF file is unavailable.")
        return resolved_path

    def delete_document(self, document: Document, session: Session) -> None:
        """Remove exactly one managed PDF and its database-owned related records."""
        pdf_path = self.resolve_document_path(document)
        if document.filename != f"{document.id}.pdf" or pdf_path.name != document.filename:
            raise DocumentStorageError("The stored PDF path does not match this document.")

        staged_path = self.storage_dir.resolve() / f".{document.id}.{uuid4().hex}.deleting"
        try:
            os.replace(pdf_path, staged_path)
        except OSError as exc:
            raise DocumentStorageError("The stored PDF could not be prepared for deletion.") from exc

        try:
            session.delete(document)
            session.commit()
        except SQLAlchemyError as exc:
            session.rollback()
            try:
                os.replace(staged_path, pdf_path)
            except OSError:
                logging.exception("Could not restore PDF after database deletion failed: %s", document.id)
            raise DocumentStorageError("The document could not be deleted safely.") from exc

        try:
            staged_path.unlink()
        except OSError:
            # The DB transaction has committed: do not report a retryable failure.
            # Keep the staged file recoverable and record the residual file in logs.
            logging.exception("Deleted document has a residual PDF file: %s", staged_path)

    @staticmethod
    def _safe_filename(filename: str | None) -> str:
        if not filename:
            return "document.pdf"
        safe_name = filename.replace("\\", "/").split("/")[-1].replace("\x00", "")
        return (safe_name or "document.pdf")[-255:]

    @staticmethod
    def _stored_path(path: Path) -> str:
        try:
            return path.resolve().relative_to(PROJECT_ROOT).as_posix()
        except ValueError:
            return str(path.resolve())

    @staticmethod
    def _remove_if_exists(path: Path) -> None:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
