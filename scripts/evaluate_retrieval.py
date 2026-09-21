"""Run a reproducible page-level retrieval benchmark against one indexed PDF."""

import argparse
import json
import sys
from pathlib import Path

import httpx


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--document-id", required=True, help="Indexed document ID")
    parser.add_argument(
        "--dataset",
        required=True,
        type=Path,
        help="JSON file containing cases with query and expected_pages",
    )
    parser.add_argument(
        "--base-url", default="http://127.0.0.1:8000", help="Backend base URL"
    )
    parser.add_argument(
        "--output", type=Path, help="Optional path for the full JSON result"
    )
    return parser.parse_args()


def load_dataset(path: Path) -> dict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"Cannot read benchmark dataset: {exc}") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("cases"), list):
        raise SystemExit("Dataset must be a JSON object containing a cases array.")
    return payload


def require_success(response: httpx.Response) -> dict:
    try:
        payload = response.json()
    except json.JSONDecodeError as exc:
        raise SystemExit(
            f"Benchmark failed with HTTP {response.status_code}: invalid JSON"
        ) from exc
    if response.is_error:
        error = payload.get("error", {}) if isinstance(payload, dict) else {}
        detail = error.get("message") or payload.get("detail") or response.reason_phrase
        raise SystemExit(f"Benchmark failed with HTTP {response.status_code}: {detail}")
    return payload


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = parse_args()
    request = load_dataset(args.dataset)
    endpoint = (
        f"{args.base_url.rstrip('/')}/api/documents/"
        f"{args.document_id}/retrieval/benchmark"
    )
    with httpx.Client(timeout=300.0) as client:
        result = require_success(client.post(endpoint, json=request))

    print(f"document_id={result['document_id']} cases={result['total']}")
    instruction = result.get("query_instruction")
    print(f"query_instruction={instruction or '(disabled)'}")
    for metric in result["metrics"]:
        print(
            f"Hit@{metric['k']}={metric['hit_rate']:.1%} "
            f"({metric['hits']}/{result['total']}) "
            f"Recall@{metric['k']}={metric['macro_recall']:.1%}"
        )
    print(f"MRR={result['mean_reciprocal_rank']:.4f}")

    misses = [
        case
        for case in result["cases"]
        if not case["metrics"][-1]["hit"]
    ]
    if misses:
        print("\nMisses at max K:")
        for case in misses:
            print(
                f"- {case['query']} | expected={case['expected_pages']} "
                f"retrieved={case['retrieved_pages']}"
            )

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"result={args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
