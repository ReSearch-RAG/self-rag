import logging
import math
from typing import List, Tuple

import httpx

from app.core.config import settings
from app.db.models.chunk import Chunk

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT_SECONDS = 30.0

# NOTE ON MODEL DIFFERENCE:
# Cloudflare Workers AI uses `@cf/baai/bge-reranker-base` (base architecture, ~278M params).
# The previous local model was `BAAI/bge-reranker-v2-m3` (v2 multilingual large, ~568M params).
# While ranking quality characteristics may differ between base and v2-m3, both models
# output cross-encoder relevance logits. The interface and score expectations are fully preserved.


def _normalize_score(val: float) -> float:
    """Map unbounded cross-encoder logits to [0, 1] range via sigmoid."""
    if 0.0 <= val <= 1.0:
        return float(val)
    return 1.0 / (1.0 + math.exp(-float(val)))


def _call_cloudflare_reranker(
    query: str,
    texts: List[str],
    model_name: str,
    account_id: str,
    api_token: str,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> List[float]:
    """Call Cloudflare Workers AI reranking endpoint."""
    if not account_id:
        raise RuntimeError("CLOUDFLARE_ACCOUNT_ID is required to call Cloudflare Workers AI.")
    if not api_token:
        raise RuntimeError("CLOUDFLARE_API_TOKEN is required to call Cloudflare Workers AI.")

    endpoint_url = (
        f"https://api.cloudflare.com/client/v4/accounts/{account_id}"
        f"/ai/run/{model_name}"
    )

    headers = {
        "Authorization": f"Bearer {api_token}",
        "Content-Type": "application/json",
        "User-Agent": "SelfCorrectingRAG-Backend/1.0",
    }

    # Cloudflare Workers AI reranker format supports query and contexts/texts
    payload = {
        "query": query,
        "contexts": [{"text": t} for t in texts],
    }

    try:
        with httpx.Client(timeout=timeout) as client:
            response = client.post(
                endpoint_url,
                json=payload,
                headers=headers,
            )
            response.raise_for_status()
            data = response.json()
    except httpx.TimeoutException as exc:
        logger.error("Cloudflare Workers AI reranker request timed out after %.1fs", timeout)
        raise RuntimeError("Cloudflare Workers AI reranker request timed out.") from exc
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        logger.error("Cloudflare Workers AI reranker returned HTTP status %d", status)
        raise RuntimeError(
            f"Cloudflare Workers AI reranker API failed with HTTP {status}."
        ) from exc
    except Exception as exc:
        logger.error("Cloudflare Workers AI reranker connection error: %s", type(exc).__name__)
        raise RuntimeError("Cloudflare Workers AI reranker request failed.") from exc

    if not data.get("success", False) and "result" not in data and "response" not in data:
        errors = data.get("errors", [])
        logger.error("Cloudflare Workers AI reranker returned error response: %s", errors)
        raise RuntimeError("Cloudflare Workers AI reranker returned an error.")

    result = data.get("result")
    items = None
    if isinstance(data.get("response"), list):
        items = data["response"]
    elif isinstance(result, list):
        items = result
    elif isinstance(result, dict) and ("response" in result or "data" in result):
        items = result.get("response") if "response" in result else result.get("data")

    scores_by_index: dict[int, float] = {}
    if isinstance(items, list):
        for idx, item in enumerate(items):
            if isinstance(item, dict):
                # Format: {"id": index, "score": score} or {"index": index, "score": score}
                item_idx = item.get("id", item.get("index", idx))
                item_score = item.get("score")
                if item_score is not None:
                    scores_by_index[int(item_idx)] = float(item_score)
            elif isinstance(item, (int, float)):
                scores_by_index[idx] = float(item)

    if len(scores_by_index) != len(texts):
        raise RuntimeError(
            f"Malformed Cloudflare reranker response: expected {len(texts)} scores, "
            f"got {len(scores_by_index)}."
        )

    return [scores_by_index[i] for i in range(len(texts))]


def rerank_chunks(
    query: str,
    candidates: List[Tuple[Chunk, float]],
    top_k: int = 5,
) -> List[Tuple[Chunk, float]]:
    """
    Rerank candidate chunks against a query using Cloudflare Workers AI (@cf/baai/bge-reranker-base).

    Args:
        query: The user's search query.
        candidates: (Chunk, initial retrieval score) pairs.
        top_k: Maximum number of reranked chunks to return.

    Returns:
        (Chunk, normalized_reranker_score) pairs sorted by descending score.
        Scores are bounded in [0, 1].
    """
    if not query.strip():
        raise ValueError("query must not be empty")

    if top_k < 1:
        raise ValueError("top_k must be at least 1")

    if not candidates:
        return []

    settings.validate_cloudflare_credentials()

    texts = [chunk.text for chunk, _ in candidates]
    scores = _call_cloudflare_reranker(
        query=query,
        texts=texts,
        model_name=settings.CLOUDFLARE_RERANKER_MODEL,
        account_id=settings.CLOUDFLARE_ACCOUNT_ID,
        api_token=settings.CLOUDFLARE_API_TOKEN,
    )

    reranked: List[Tuple[Chunk, float]] = []
    for (chunk, _), score in zip(candidates, scores):
        normalized = _normalize_score(float(score))
        reranked.append((chunk, normalized))

    reranked.sort(key=lambda item: item[1], reverse=True)
    return reranked[:top_k]
