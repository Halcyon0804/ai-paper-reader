"""Manually verify the providers configured in the project's local .env file."""

import asyncio
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.providers.errors import ProviderError  # noqa: E402
from app.providers.factory import get_embedding_provider, get_llm_provider  # noqa: E402
from app.providers.types import ChatMessage  # noqa: E402


async def test_llm() -> bool:
    print("\n[LLM]")
    try:
        provider = get_llm_provider()
        print(f"provider={provider.provider_name} model={provider.model}")
        health = await provider.health_check()
        print(f"health={'PASS' if health.available else 'FAIL'} detail={health.detail}")
        if not health.available:
            print("chat=SKIP (provider or model is unavailable)")
            return False
        response = await provider.chat(
            [ChatMessage(role="user", content="Explain RAG in one sentence.")]
        )
        print(f"chat=PASS response_chars={len(response)}")
        return True
    except ProviderError as exc:
        print(f"llm=FAIL code={exc.code} message={exc}")
        return False


async def test_embedding() -> bool:
    print("\n[Embedding]")
    try:
        provider = get_embedding_provider()
        print(f"provider={provider.provider_name} model={provider.model}")
        health = await provider.health_check()
        print(f"health={'PASS' if health.available else 'FAIL'} detail={health.detail}")
        if not health.available:
            print("embedding=SKIP (provider or model is unavailable)")
            return False
        vector = await provider.embed_text("Retrieval augmented generation")
        print(f"embedding=PASS dimensions={len(vector)}")
        return True
    except ProviderError as exc:
        print(f"embedding=FAIL code={exc.code} message={exc}")
        return False


async def main() -> int:
    llm_ok, embedding_ok = await asyncio.gather(test_llm(), test_embedding())
    print(f"\nSummary: llm={'PASS' if llm_ok else 'NOT READY'}, "
          f"embedding={'PASS' if embedding_ok else 'NOT READY'}")
    return 0 if llm_ok and embedding_ok else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

