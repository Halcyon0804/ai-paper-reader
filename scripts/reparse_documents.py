"""Re-parse stored PDFs with the current reading-order logic and rebuild chunks.

Run this after changing how page text is extracted so that papers imported earlier
use the same page text as new uploads.  Chunk text changes, so the stored vectors of
the affected documents are removed and each document must be indexed again.
"""

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from sqlalchemy import delete, select  # noqa: E402

from app.config import settings  # noqa: E402
from app.db.database import SessionLocal, initialize_database  # noqa: E402
from app.db.models import ChunkEmbedding, Document, Page  # noqa: E402
from app.errors import ApplicationError  # noqa: E402
from app.services.chunking import ChunkingService, PageAwareChunker  # noqa: E402
from app.services.pdf_service import PDFParser  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--document-id",
        action="append",
        default=None,
        help="Re-parse only these document IDs (repeatable). Defaults to every document.",
    )
    return parser.parse_args()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = parse_args()
    initialize_database()

    pdf_parser = PDFParser(min_page_text_chars=settings.min_page_text_chars)
    chunking = ChunkingService(
        PageAwareChunker(
            max_chars=settings.chunk_size_chars,
            overlap_chars=settings.chunk_overlap_chars,
            min_chars=settings.chunk_min_chars,
        )
    )
    exit_code = 0

    with SessionLocal() as session:
        query = select(Document).order_by(Document.created_at)
        if args.document_id:
            query = query.where(Document.id.in_(args.document_id))
        documents = list(session.scalars(query))
        if not documents:
            print("No matching documents.")
            return 1

        for document in documents:
            stored_path = Path(document.file_path)
            if not stored_path.is_absolute():
                stored_path = PROJECT_ROOT / stored_path
            if not stored_path.is_file():
                print(f"SKIP {document.title}: stored PDF is missing ({stored_path})")
                exit_code = 1
                continue

            try:
                parsed = pdf_parser.parse(
                    stored_path, fallback_title=document.original_filename
                )
                pages = list(
                    session.scalars(
                        select(Page)
                        .where(Page.document_id == document.id)
                        .order_by(Page.pdf_page_number)
                    )
                )
                by_number = {page.pdf_page_number: page for page in pages}
                for parsed_page in parsed.pages:
                    page = by_number.get(parsed_page.pdf_page_number)
                    if page is None:
                        continue
                    page.text = parsed_page.text
                    page.has_text = parsed_page.has_text
                    page.char_count = parsed_page.char_count
                    page.page_label = parsed_page.page_label
                document.parse_status = parsed.parse_status
                document.text_page_count = parsed.text_page_count
                session.flush()

                session.execute(
                    delete(ChunkEmbedding).where(
                        ChunkEmbedding.document_id == document.id
                    )
                )
                chunks = chunking.rebuild(
                    session, document_id=document.id, pages=pages
                )
            except ApplicationError as exc:
                session.rollback()
                print(f"FAILED {document.title}: {exc}")
                exit_code = 1
                continue
            except OSError as exc:
                session.rollback()
                print(f"FAILED {document.title}: {exc}")
                exit_code = 1
                continue

            print(
                f"REPARSED {document.title} ({document.id}) "
                f"pages={parsed.page_count} text_pages={parsed.text_page_count} "
                f"chunks={len(chunks)}"
            )

    print(
        "\nStored vectors for the re-parsed documents were removed. "
        "Index them again from the reader UI before running retrieval or RAG."
    )
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
