
import logging
import os
from functools import lru_cache

import httpx
from dotenv import load_dotenv
from google import genai

from app.core.config import settings

load_dotenv()

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def get_gemini_client() -> genai.Client:
    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is missing. Add it to backend/.env."
        )

    return genai.Client(api_key=api_key)


def _generate_with_gemini(
    prompt: str,
    temperature: float,
    max_output_tokens: int,
) -> str:
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    response = get_gemini_client().models.generate_content(
        model=model,
        contents=prompt,
        config={
            "temperature": temperature,
            "max_output_tokens": max_output_tokens,
        },
    )
    if not response.text:
        raise RuntimeError("Gemini returned an empty response")
    return response.text.strip()


def _generate_with_cloudflare(
    prompt: str,
    temperature: float,
    max_output_tokens: int,
) -> str:
    settings.validate_cloudflare_credentials()
    account_id = settings.CLOUDFLARE_ACCOUNT_ID
    api_token = settings.CLOUDFLARE_API_TOKEN
    model = os.getenv("CLOUDFLARE_LLM_MODEL", settings.CLOUDFLARE_LLM_MODEL)

    endpoint_url = (
        f"https://api.cloudflare.com/client/v4/accounts/{account_id}"
        f"/ai/run/{model}"
    )
    headers = {
        "Authorization": f"Bearer {api_token}",
        "Content-Type": "application/json",
        "User-Agent": "SelfCorrectingRAG-Backend/1.0",
    }
    payload = {
        "messages": [{"role": "user", "content": prompt}],
        "temperature": temperature,
        "max_tokens": max_output_tokens,
    }

    try:
        with httpx.Client(timeout=60.0) as client:
            response = client.post(endpoint_url, json=payload, headers=headers)
            response.raise_for_status()
            data = response.json()
    except httpx.TimeoutException as exc:
        raise RuntimeError("Cloudflare Workers AI LLM request timed out.") from exc
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        raise RuntimeError(
            f"Cloudflare Workers AI LLM API failed with HTTP {status}: {exc.response.text}"
        ) from exc

    if not data.get("success", False) and "result" not in data:
        raise RuntimeError(f"Cloudflare Workers AI LLM returned an error: {data.get('errors')}")

    result = data.get("result") or {}
    text = result.get("response")
    if not text and isinstance(result.get("choices"), list) and result["choices"]:
        message = result["choices"][0].get("message") or {}
        text = message.get("content")

    if not isinstance(text, str) or not text.strip():
        raise RuntimeError("Cloudflare Workers AI returned an empty response")

    return text.strip()


def generate_text(
    prompt: str,
    temperature: float = 0.2,
    max_output_tokens: int = 1024,
) -> str:
    """Generate text using the configured LLM provider (defaults to Cloudflare Workers AI)."""
    if not prompt or not prompt.strip():
        raise ValueError("prompt must not be empty")

    if not 0 <= temperature <= 2:
        raise ValueError("temperature must be between 0 and 2")

    if max_output_tokens < 1:
        raise ValueError("max_output_tokens must be at least 1")

    provider = (os.getenv("LLM_PROVIDER") or settings.LLM_PROVIDER or "cloudflare").strip().lower()

    if provider == "gemini":
        try:
            return _generate_with_gemini(prompt, temperature, max_output_tokens)
        except Exception as exc:
            if "FAILED_PRECONDITION" in str(exc) or "location is not supported" in str(exc).lower():
                logger.warning("Gemini geo-restricted; falling back to Cloudflare Workers AI")
                return _generate_with_cloudflare(prompt, temperature, max_output_tokens)
            raise

    return _generate_with_cloudflare(prompt, temperature, max_output_tokens)
