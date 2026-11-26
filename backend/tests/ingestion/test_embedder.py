import math
from unittest.mock import MagicMock, patch
import pytest
import httpx

from app.ingestion.embedder import Embedder, estimate_token_count, _normalize_vector


@pytest.fixture
def embedder():
    return Embedder(
        account_id="mock_acc",
        api_token="mock_tok",
        model_name="@cf/baai/bge-m3",
    )


def test_embedder_single_and_batch(embedder):
    fake_vector_1 = [0.05] * 1024
    fake_vector_2 = [0.10] * 1024

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "success": True,
        "result": {
            "shape": [2, 1024],
            "data": [fake_vector_1, fake_vector_2],
        },
    }

    with patch("httpx.Client.post", return_value=mock_response) as mock_post:
        texts = [
            "PostgreSQL is a relational database.",
            "Vector databases store numerical representations of text.",
        ]
        embeddings = embedder.embed(texts)

    assert len(embeddings) == 2
    assert len(embeddings[0]) == 1024
    assert len(embeddings[1]) == 1024

    # Verify unit normalization contract
    norm_0 = math.sqrt(sum(x * x for x in embeddings[0]))
    norm_1 = math.sqrt(sum(x * x for x in embeddings[1]))
    assert pytest.approx(norm_0, rel=1e-5) == 1.0
    assert pytest.approx(norm_1, rel=1e-5) == 1.0

    mock_post.assert_called_once()
    _, kwargs = mock_post.call_args
    assert kwargs["json"]["text"] == texts
    assert "Bearer mock_tok" in kwargs["headers"]["Authorization"]


def test_embedder_dimension_mismatch(embedder):
    # Cloudflare returns 512 dimensions instead of 1024
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "success": True,
        "result": {
            "data": [[0.1] * 512],
        },
    }

    with patch("httpx.Client.post", return_value=mock_response):
        with pytest.raises(ValueError, match="Embedding dimension mismatch"):
            embedder.embed(["test text"])


def test_embedder_missing_credentials(monkeypatch):
    monkeypatch.setattr("app.ingestion.embedder.settings.CLOUDFLARE_ACCOUNT_ID", None)
    monkeypatch.setattr("app.ingestion.embedder.settings.CLOUDFLARE_API_TOKEN", None)

    emb = Embedder(account_id=None, api_token=None)
    with pytest.raises(RuntimeError, match="CLOUDFLARE_ACCOUNT_ID is required"):
        emb.embed(["test text"])

    emb_with_acc = Embedder(account_id="acc", api_token=None)
    with pytest.raises(RuntimeError, match="CLOUDFLARE_API_TOKEN is required"):
        emb_with_acc.embed(["test text"])


def test_embedder_http_error(embedder):
    mock_response = MagicMock()
    mock_response.status_code = 401
    mock_response.raise_for_status.side_effect = httpx.HTTPStatusError(
        "Unauthorized", request=MagicMock(), response=mock_response
    )

    with patch("httpx.Client.post", return_value=mock_response):
        with pytest.raises(RuntimeError, match="HTTP 401"):
            embedder.embed(["test text"])


def test_embedder_timeout(embedder):
    with patch("httpx.Client.post", side_effect=httpx.TimeoutException("Timed out")):
        with pytest.raises(RuntimeError, match="timed out"):
            embedder.embed(["test text"])


def test_embedder_malformed_response(embedder):
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "success": True,
        "result": {"data": []},
    }

    with patch("httpx.Client.post", return_value=mock_response):
        with pytest.raises(RuntimeError, match="Malformed Cloudflare embedding response"):
            embedder.embed(["test text"])


def test_embedder_empty_input(embedder):
    assert embedder.embed([]) == []


def test_token_counting_heuristic(embedder):
    text = "FastAPI is a modern, fast web framework for building APIs with Python."
    count = embedder.count_tokens(text)
    assert count > 0
    assert count == estimate_token_count(text)
    assert estimate_token_count("") == 0
