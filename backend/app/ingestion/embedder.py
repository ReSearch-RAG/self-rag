import logging
import math
from functools import lru_cache
from typing import List

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

EMBEDDING_DIMENSION = 1024
DEFAULT_TIMEOUT_SECONDS = 30.0
MAX_BATCH_SIZE = 32


def _normalize_vector(vec: List[float]) -> List[float]:
    """L2-normalize a float vector to preserve unit length."""
    norm = math.sqrt(sum(x * x for x in vec))
    if norm > 0.0:
        return [x / norm for x in vec]
    return vec


def estimate_token_count(text: str) -> int:
    """
    Estimate token count without loading a heavyweight HuggingFace tokenizer.

    Heuristic:
    - Subword tokenizers (like BGE/XLM-RoBERTa) average ~3.5 to 4 characters per token
      for English text and ~1.3 tokens per whitespace-delimited word.
    - We use max(len(text) // 4, int(len(text.split()) * 1.3)) to conservatively estimate
      tokens for mixed prose, code, and punctuation.
    - Note: This heuristic is approximate to keep memory footprint within Render Free limits (512 MB).
    """
    if not text:
        return 0
    char_estimate = len(text) // 4
    word_estimate = int(len(text.split()) * 1.3)
    return max(1, max(char_estimate, word_estimate))


class Embedder:
    """
    Cloudflare Workers AI embedding client for @cf/baai/bge-m3.
    Replaces local SentenceTransformer inference to run within Render Free (512 MB RAM).
    """

    def __init__(
        self,
        account_id: str = None,
        api_token: str = None,
        model_name: str = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ):
        self.account_id = account_id or settings.CLOUDFLARE_ACCOUNT_ID
        self.api_token = api_token or settings.CLOUDFLARE_API_TOKEN
        self.model_name = model_name or settings.CLOUDFLARE_EMBEDDING_MODEL
        self.timeout = timeout

    @property
    def endpoint_url(self) -> str:
        if not self.account_id:
            raise RuntimeError(
                "CLOUDFLARE_ACCOUNT_ID is required to call Cloudflare Workers AI."
            )
        return (
            f"https://api.cloudflare.com/client/v4/accounts/{self.account_id}"
            f"/ai/run/{self.model_name}"
        )

    def _call_cloudflare_api(self, texts: List[str]) -> List[List[float]]:
        if not self.account_id:
            raise RuntimeError(
                "CLOUDFLARE_ACCOUNT_ID is required to call Cloudflare Workers AI."
            )
        if not self.api_token:
            raise RuntimeError(
                "CLOUDFLARE_API_TOKEN is required to call Cloudflare Workers AI."
            )

        headers = {
            "Authorization": f"Bearer {self.api_token}",
            "Content-Type": "application/json",
            "User-Agent": "SelfCorrectingRAG-Backend/1.0",
        }

        payload = {"text": texts}

        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(
                    self.endpoint_url,
                    json=payload,
                    headers=headers,
                )
                response.raise_for_status()
                data = response.json()
        except httpx.TimeoutException as exc:
            logger.error("Cloudflare Workers AI embedding request timed out after %.1fs", self.timeout)
            raise RuntimeError("Cloudflare Workers AI embedding request timed out.") from exc
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            logger.error("Cloudflare Workers AI embedding returned HTTP status %d", status)
            raise RuntimeError(
                f"Cloudflare Workers AI embedding API failed with HTTP {status}."
            ) from exc
        except Exception as exc:
            logger.error("Cloudflare Workers AI embedding connection error: %s", type(exc).__name__)
            raise RuntimeError("Cloudflare Workers AI embedding request failed.") from exc

        if not data.get("success", False) and "result" not in data:
            errors = data.get("errors", [])
            logger.error("Cloudflare Workers AI returned error response: %s", errors)
            raise RuntimeError("Cloudflare Workers AI embedding returned an error.")

        result = data.get("result", {})
        raw_embeddings = None

        if isinstance(result, dict) and "data" in result:
            raw_data = result["data"]
            if isinstance(raw_data, list) and len(raw_data) > 0:
                if isinstance(raw_data[0], list):
                    raw_embeddings = raw_data
                elif isinstance(raw_data[0], (int, float)):
                    raw_embeddings = [raw_data]
        elif isinstance(result, list) and len(result) > 0:
            if isinstance(result[0], list):
                raw_embeddings = result
            elif isinstance(result[0], (int, float)):
                raw_embeddings = [result]

        if raw_embeddings is None or len(raw_embeddings) != len(texts):
            raise RuntimeError(
                f"Malformed Cloudflare embedding response: expected {len(texts)} embeddings, "
                f"got {len(raw_embeddings) if raw_embeddings else 0}."
            )

        validated: List[List[float]] = []
        for idx, vec in enumerate(raw_embeddings):
            if len(vec) != EMBEDDING_DIMENSION:
                raise ValueError(
                    f"Embedding dimension mismatch at index {idx}: "
                    f"expected {EMBEDDING_DIMENSION}, got {len(vec)}."
                )
            validated.append(_normalize_vector([float(x) for x in vec]))

        return validated

    def embed(self, texts: List[str], batch_size: int = MAX_BATCH_SIZE) -> List[List[float]]:
        """
        Generate 1024-dimensional normalized embeddings for input texts.
        Supports single-text and batched embedding generation.
        """
        if not texts:
            return []

        # Validate non-empty content
        cleaned = [t if isinstance(t, str) else str(t) for t in texts]

        all_embeddings: List[List[float]] = []
        for i in range(0, len(cleaned), batch_size):
            batch = cleaned[i : i + batch_size]
            batch_embeddings = self._call_cloudflare_api(batch)
            all_embeddings.extend(batch_embeddings)

        return all_embeddings

    def count_tokens(self, text: str) -> int:
        """Lightweight token count estimation without loading HuggingFace models."""
        return estimate_token_count(text)


@lru_cache(maxsize=1)
def get_embedder() -> Embedder:
    """Return the singleton Embedder client using Cloudflare Workers AI."""
    settings.validate_cloudflare_credentials()
    logger.info("Initializing Cloudflare Workers AI embedder with model %s", settings.CLOUDFLARE_EMBEDDING_MODEL)
    return Embedder()
