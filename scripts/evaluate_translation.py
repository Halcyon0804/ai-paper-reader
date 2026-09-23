"""Benchmark local selected-text translation quality and streaming latency."""

import argparse
import json
import sys
import time
from dataclasses import asdict
from pathlib import Path

import httpx


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.services.translation_evaluation import (  # noqa: E402
    score_translation,
    summarize_translation_scores,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--document-id", required=True, help="Parsed document ID")
    parser.add_argument(
        "--dataset", required=True, type=Path, help="Translation benchmark JSON"
    )
    parser.add_argument(
        "--base-url", default="http://127.0.0.1:8000", help="Backend base URL"
    )
    parser.add_argument("--output", type=Path, help="Optional full JSON result path")
    return parser.parse_args()


def load_dataset(path: Path) -> dict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"Cannot read translation benchmark dataset: {exc}") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("cases"), list):
        raise SystemExit("Dataset must be a JSON object containing a cases array.")
    if not payload["cases"]:
        raise SystemExit("Translation benchmark dataset must contain at least one case.")
    return payload


def run_stream_case(
    client: httpx.Client,
    *,
    endpoint: str,
    text: str,
    pdf_page_number: int,
) -> tuple[dict, float, float]:
    started = time.perf_counter()
    first_token_at: float | None = None
    done: dict | None = None

    with client.stream(
        "POST",
        endpoint,
        json={
            "action": "translate",
            "text": text,
            "pdf_page_number": pdf_page_number,
        },
    ) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if not line.startswith("data: "):
                continue
            try:
                event = json.loads(line.removeprefix("data: "))
            except json.JSONDecodeError as exc:
                raise SystemExit("Translation stream returned invalid JSON.") from exc
            if event.get("type") == "error":
                raise SystemExit(
                    f"Translation failed: {event.get('message', 'unknown error')}"
                )
            if event.get("type") == "token" and event.get("text"):
                if first_token_at is None:
                    first_token_at = time.perf_counter()
            if event.get("type") == "done":
                done = event

    finished = time.perf_counter()
    if done is None:
        raise SystemExit("Translation stream ended without a done event.")
    if first_token_at is None:
        raise SystemExit("Translation stream returned no text token.")
    return done, first_token_at - started, finished - started


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = parse_args()
    dataset = load_dataset(args.dataset)
    expected_provider = str(dataset.get("expected_provider", "ollama"))
    expected_model = str(dataset.get("expected_model", "qwen3.5:4b"))
    min_chinese_ratio = float(dataset.get("min_chinese_character_ratio", 0.15))
    endpoint = (
        f"{args.base_url.rstrip('/')}/api/documents/{args.document_id}"
        "/selection-action/stream"
    )
    result_cases: list[dict] = []
    scores = []
    first_token_samples: list[float] = []
    total_samples: list[float] = []
    route_passes = 0
    source_passes = 0

    with httpx.Client(timeout=300.0) as client:
        for index, case in enumerate(dataset["cases"], start=1):
            case_id = str(case.get("id") or f"case-{index}")
            done, first_token_seconds, total_seconds = run_stream_case(
                client,
                endpoint=endpoint,
                text=str(case["text"]),
                pdf_page_number=int(case["pdf_page_number"]),
            )
            score = score_translation(
                result=str(done["result"]),
                preserve_tokens=[str(token) for token in case.get("preserve_tokens", [])],
                required_terms=[
                    [str(term) for term in alternatives]
                    for alternatives in case.get("required_terms", [])
                ],
                min_chinese_character_ratio=min_chinese_ratio,
            )
            route_correct = (
                done.get("llm_provider") == expected_provider
                and done.get("llm_model") == expected_model
            )
            source_correct = (
                int(done.get("pdf_page_number", 0)) == int(case["pdf_page_number"])
                and " ".join(str(done.get("source_text", "")).split())
                == " ".join(str(case["text"]).split())
            )
            case_passed = score.passed and route_correct and source_correct
            route_passes += int(route_correct)
            source_passes += int(source_correct)
            scores.append(score)
            first_token_samples.append(first_token_seconds)
            total_samples.append(total_seconds)
            result_cases.append(
                {
                    "id": case_id,
                    "pdf_page_number": int(case["pdf_page_number"]),
                    "source_text": case["text"],
                    "result": done["result"],
                    "llm_provider": done.get("llm_provider"),
                    "llm_model": done.get("llm_model"),
                    "first_token_seconds": first_token_seconds,
                    "total_seconds": total_seconds,
                    "route_correct": route_correct,
                    "source_correct": source_correct,
                    "quality": asdict(score),
                    "passed": case_passed,
                }
            )
            status = "PASS" if case_passed else "FAIL"
            print(
                f"[{index}/{len(dataset['cases'])}] {status} {case_id} "
                f"first_token={first_token_seconds:.2f}s total={total_seconds:.2f}s "
                f"model={done.get('llm_provider')}/{done.get('llm_model')}"
            )

    quality_summary = summarize_translation_scores(
        scores,
        first_token_seconds=first_token_samples,
        total_seconds=total_samples,
    )
    passed = sum(int(case["passed"]) for case in result_cases)
    summary = {
        **asdict(quality_summary),
        "passed": passed,
        "pass_rate": passed / len(result_cases),
        "route_passes": route_passes,
        "source_passes": source_passes,
    }
    result = {
        "document_id": args.document_id,
        "dataset": dataset.get("name"),
        "expected_provider": expected_provider,
        "expected_model": expected_model,
        "summary": summary,
        "cases": result_cases,
    }
    print(
        "\n"
        f"overall={passed}/{len(result_cases)} ({summary['pass_rate']:.1%})\n"
        f"route={route_passes}/{len(result_cases)}\n"
        f"source_validation={source_passes}/{len(result_cases)}\n"
        f"first_token_median={quality_summary.median_first_token_seconds:.2f}s "
        f"p95={quality_summary.p95_first_token_seconds:.2f}s\n"
        f"total_median={quality_summary.median_total_seconds:.2f}s "
        f"p95={quality_summary.p95_total_seconds:.2f}s"
    )

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"result={args.output.resolve()}")
    return 0 if passed == len(result_cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
