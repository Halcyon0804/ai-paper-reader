"""Evaluate grounded answers, refusals, concepts, and citation pages."""

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

import httpx


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.services.rag_evaluation import (  # noqa: E402
    score_rag_answer,
    summarize_rag_scores,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--document-id", required=True, help="Indexed document ID")
    parser.add_argument("--dataset", required=True, type=Path, help="RAG benchmark JSON")
    parser.add_argument(
        "--base-url", default="http://127.0.0.1:8000", help="Backend base URL"
    )
    parser.add_argument("--output", type=Path, help="Optional full JSON result path")
    parser.add_argument(
        "--reuse-responses",
        type=Path,
        help="Reuse saved API responses and only recalculate benchmark scores",
    )
    return parser.parse_args()


def load_dataset(path: Path) -> dict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"Cannot read RAG benchmark dataset: {exc}") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("cases"), list):
        raise SystemExit("Dataset must be a JSON object containing a cases array.")
    if not payload["cases"]:
        raise SystemExit("RAG benchmark dataset must contain at least one case.")
    return payload


def require_success(response: httpx.Response, case_id: str) -> dict:
    try:
        payload = response.json()
    except json.JSONDecodeError as exc:
        raise SystemExit(
            f"Case {case_id} failed with HTTP {response.status_code}: invalid JSON"
        ) from exc
    if response.is_error:
        error = payload.get("error", {}) if isinstance(payload, dict) else {}
        detail = error.get("message") or payload.get("detail") or response.reason_phrase
        raise SystemExit(
            f"Case {case_id} failed with HTTP {response.status_code}: {detail}"
        )
    return payload


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = parse_args()
    dataset = load_dataset(args.dataset)
    top_k = int(dataset.get("top_k", 5))
    min_score = float(dataset.get("min_score", 0.0))
    endpoint = f"{args.base_url.rstrip('/')}/api/documents/{args.document_id}/ask"
    reused_responses = load_saved_responses(args.reuse_responses)
    result_cases = []
    scores = []

    with httpx.Client(timeout=300.0) as client:
        for index, case in enumerate(dataset["cases"], start=1):
            case_id = str(case.get("id") or f"case-{index}")
            response = reused_responses.get(case_id)
            response_source = "reused"
            if response is None:
                response_source = "live"
                response = require_success(
                    client.post(
                        endpoint,
                        json={
                            "query": case["query"],
                            "top_k": top_k,
                            "min_score": min_score,
                        },
                    ),
                    case_id,
                )
            citation_pages = [
                int(citation["pdf_page_number"])
                for citation in response.get("citations", [])
            ]
            score = score_rag_answer(
                answer=response["answer"],
                actual_refused=bool(response["refused"]),
                citation_pages=citation_pages,
                expected_refused=bool(case.get("expected_refused", False)),
                expected_pages=[int(page) for page in case.get("expected_pages", [])],
                required_concepts=[
                    [str(term) for term in group]
                    for group in case.get("required_concepts", [])
                ],
            )
            scores.append(score)
            result_cases.append(
                {
                    "id": case_id,
                    "category": case.get("category", "unspecified"),
                    "query": case["query"],
                    "expected": {
                        "refused": bool(case.get("expected_refused", False)),
                        "pages": case.get("expected_pages", []),
                        "required_concepts": case.get("required_concepts", []),
                    },
                    "response": response,
                    "response_source": response_source,
                    "score": asdict(score),
                }
            )
            status = "PASS" if score.passed else "FAIL"
            print(
                f"[{index}/{len(dataset['cases'])}] {status} {case_id} "
                f"refused={response['refused']} pages={score.citation_pages}"
            )

    summary = summarize_rag_scores(scores)
    result = {
        "document_id": args.document_id,
        "dataset": dataset.get("name"),
        "top_k": top_k,
        "min_score": min_score,
        "summary": asdict(summary),
        "cases": result_cases,
    }
    print(
        "\n"
        f"overall={summary.passed}/{summary.total} ({summary.pass_rate:.1%})\n"
        f"refusal_accuracy={summary.refusal_accuracy:.1%}\n"
        f"grounded_answer_rate={_percent(summary.grounded_answer_rate)}\n"
        f"concept_pass_rate={_percent(summary.concept_pass_rate)}\n"
        f"correct_refusal_rate={_percent(summary.correct_refusal_rate)}"
    )

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"result={args.output.resolve()}")
    return 0 if summary.passed == summary.total else 1


def _percent(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1%}"


def load_saved_responses(path: Path | None) -> dict[str, dict]:
    if path is None:
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"Cannot read saved RAG results: {exc}") from exc
    cases = payload.get("cases") if isinstance(payload, dict) else None
    if not isinstance(cases, list):
        raise SystemExit("Saved RAG results must contain a cases array.")
    return {
        str(case["id"]): case["response"]
        for case in cases
        if isinstance(case, dict)
        and isinstance(case.get("id"), str)
        and isinstance(case.get("response"), dict)
    }


if __name__ == "__main__":
    raise SystemExit(main())
