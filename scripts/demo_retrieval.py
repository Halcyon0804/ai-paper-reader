"""Upload a PDF, build its Ollama embedding index, and run one search."""

import argparse
import json
import sys
from pathlib import Path

import httpx
import pymupdf


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pdf",
        type=Path,
        help="PDF file to upload; omit it to generate the built-in three-page sample",
    )
    parser.add_argument(
        "--query",
        default="这篇论文的实验使用了什么数据集？",
        help="Question or search query",
    )
    parser.add_argument("--top-k", type=int, default=5, choices=range(1, 21))
    parser.add_argument(
        "--base-url", default="http://127.0.0.1:8000", help="Backend base URL"
    )
    return parser.parse_args()


def create_sample_pdf(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pdf = pymupdf.open()
    pdf.set_metadata({"title": "AI Paper Reader Retrieval Demo"})
    texts = [
        (
            "Introduction. Retrieval augmented generation helps language models "
            "answer questions using evidence from academic papers. This page "
            "explains the system motivation and architecture."
        ),
        (
            "Dataset and Experiments. We evaluate the method on the QASPER "
            "scientific question answering dataset. The benchmark contains "
            "questions and evidence annotations from research papers."
        ),
        (
            "Optimization Results. The proposed method improves citation precision "
            "and reduces unsupported answers. This page discusses accuracy, "
            "latency, and limitations."
        ),
    ]
    for text in texts:
        page = pdf.new_page()
        page.insert_textbox(
            pymupdf.Rect(72, 72, 540, 760), text, fontsize=11, fontname="helv"
        )
    pdf.save(path)
    pdf.close()


def require_success(response: httpx.Response, action: str) -> dict:
    try:
        payload = response.json()
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"{action} failed with HTTP {response.status_code}: invalid JSON response"
        ) from exc
    if response.is_error:
        error = payload.get("error", {}) if isinstance(payload, dict) else {}
        message = error.get("message") or f"HTTP {response.status_code}"
        raise RuntimeError(f"{action} failed: {message}")
    return payload


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = parse_args()
    if args.pdf is None:
        pdf_path = PROJECT_ROOT / "data" / "papers" / "retrieval-demo-sample.pdf"
        create_sample_pdf(pdf_path)
        print(f"sample_pdf={pdf_path}")
    else:
        pdf_path = args.pdf.resolve()
    if not pdf_path.is_file() or pdf_path.suffix.lower() != ".pdf":
        raise SystemExit(f"PDF not found: {pdf_path}")

    base_url = args.base_url.rstrip("/")
    with httpx.Client(timeout=300.0) as client:
        health = client.get(f"{base_url}/api/health")
        require_success(health, "Backend health check")

        with pdf_path.open("rb") as pdf_file:
            upload = client.post(
                f"{base_url}/api/documents/upload",
                files={"file": (pdf_path.name, pdf_file, "application/pdf")},
            )
        upload_data = require_success(upload, "PDF upload")
        document = upload_data["document"]
        document_id = document["id"]
        print(
            f"upload=PASS document_id={document_id} "
            f"pages={document['page_count']} status={document['parse_status']}"
        )

        index = client.post(f"{base_url}/api/documents/{document_id}/index")
        index_data = require_success(index, "Vector indexing")
        print(
            f"index=PASS provider={index_data['provider']} "
            f"model={index_data['model']} chunks={index_data['indexed_chunks']} "
            f"dimensions={index_data['dimensions']}"
        )

        search = client.post(
            f"{base_url}/api/documents/{document_id}/search",
            json={"query": args.query, "top_k": args.top_k, "min_score": 0.0},
        )
        search_data = require_success(search, "Vector search")

    print(f"\nquery={args.query}")
    hits = search_data["hits"]
    if not hits:
        print("hits=0")
        return 0
    for rank, hit in enumerate(hits, start=1):
        excerpt = " ".join(hit["text"].split())[:240]
        print(
            f"#{rank} page={hit['pdf_page_number']} "
            f"score={hit['score']:.4f} chunk={hit['chunk_index']}"
        )
        print(f"   {excerpt}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
