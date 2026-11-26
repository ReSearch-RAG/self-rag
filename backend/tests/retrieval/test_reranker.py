from unittest.mock import MagicMock, patch
import pytest
import httpx

from app.db.models.chunk import Chunk
from app.retrieval.reranker import rerank_chunks, _call_cloudflare_reranker, _normalize_score


@pytest.fixture
def candidates():
    chunk_a = Chunk(id=1, text="Information about neural networks", page_number=1, section="Intro")
    chunk_b = Chunk(id=2, text="Information about database indexing", page_number=2, section="Methods")
    chunk_c = Chunk(id=3, text="Information about transformers", page_number=3, section="Results")

    return [
        (chunk_a, 0.03),
        (chunk_b, 0.02),
        (chunk_c, 0.01),
    ]


@pytest.fixture
def mock_cf_settings():
    with patch("app.retrieval.reranker.settings") as mock_settings:
        mock_settings.CLOUDFLARE_ACCOUNT_ID = "mock_acc_123"
        mock_settings.CLOUDFLARE_API_TOKEN = "mock_token_abc"
        mock_settings.CLOUDFLARE_RERANKER_MODEL = "@cf/baai/bge-reranker-base"
        mock_settings.validate_cloudflare_credentials.return_value = None
        yield mock_settings


def test_rerank_chunks_sorts_by_descending_score(candidates, mock_cf_settings):
    # Cloudflare returns scores corresponding to candidates in order: chunk_a=0.2, chunk_b=0.9, chunk_c=0.5
    with patch("app.retrieval.reranker._call_cloudflare_reranker", return_value=[0.2, 0.9, 0.5]):
        results = rerank_chunks(
            query="database indexing",
            candidates=candidates,
            top_k=3,
        )

    # chunk_b (0.9) > chunk_c (0.5) > chunk_a (0.2)
    assert [chunk.id for chunk, _ in results] == [2, 3, 1]
    assert [score for _, score in results] == [0.9, 0.5, 0.2]
    # Verify metadata preserved
    assert results[0][0].section == "Methods"
    assert results[0][0].page_number == 2


def test_rerank_chunks_respects_top_k(candidates, mock_cf_settings):
    with patch("app.retrieval.reranker._call_cloudflare_reranker", return_value=[0.2, 0.9, 0.5]):
        results = rerank_chunks(
            query="database indexing",
            candidates=candidates,
            top_k=2,
        )

    assert len(results) == 2
    assert [chunk.id for chunk, _ in results] == [2, 3]


def test_rerank_chunks_returns_empty_for_no_candidates(mock_cf_settings):
    with patch("app.retrieval.reranker._call_cloudflare_reranker") as mock_call:
        results = rerank_chunks(
            query="database indexing",
            candidates=[],
        )

    assert results == []
    mock_call.assert_not_called()


@pytest.mark.parametrize(
    "query,candidates,top_k",
    [
        ("", [], 5),
        ("   ", [], 5),
        ("valid query", [], 0),
    ],
)
def test_rerank_chunks_rejects_invalid_inputs(query, candidates, top_k):
    with pytest.raises(ValueError):
        rerank_chunks(query=query, candidates=candidates, top_k=top_k)


def test_rerank_chunks_missing_credentials(candidates):
    with patch("app.retrieval.reranker.settings") as mock_settings:
        mock_settings.validate_cloudflare_credentials.side_effect = RuntimeError("Missing credentials")
        with pytest.raises(RuntimeError, match="Missing credentials"):
            rerank_chunks(query="test", candidates=candidates)


def test_call_cloudflare_reranker_success():
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "success": True,
        "result": [
            {"id": 0, "score": 0.85},
            {"id": 1, "score": 0.35},
        ],
    }

    with patch("httpx.Client.post", return_value=mock_response) as mock_post:
        scores = _call_cloudflare_reranker(
            query="search query",
            texts=["passage 1", "passage 2"],
            model_name="@cf/baai/bge-reranker-base",
            account_id="acc_id",
            api_token="token_xyz",
        )

    assert scores == [0.85, 0.35]
    mock_post.assert_called_once()
    args, kwargs = mock_post.call_args
    assert kwargs["json"]["query"] == "search query"
    assert kwargs["json"]["contexts"] == [{"text": "passage 1"}, {"text": "passage 2"}]
    assert "Bearer token_xyz" in kwargs["headers"]["Authorization"]


def test_call_cloudflare_reranker_handles_list_scores():
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "success": True,
        "result": [0.77, 0.22],
    }

    with patch("httpx.Client.post", return_value=mock_response):
        scores = _call_cloudflare_reranker(
            query="query",
            texts=["text A", "text B"],
            model_name="model",
            account_id="acc",
            api_token="tok",
        )

    assert scores == [0.77, 0.22]


def test_call_cloudflare_reranker_handles_result_response_envelope():
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "success": True,
        "result": {
            "response": [
                {"id": 1, "score": 3.45},
                {"id": 0, "score": -1.21},
            ]
        },
    }

    with patch("httpx.Client.post", return_value=mock_response):
        scores = _call_cloudflare_reranker(
            query="query",
            texts=["text A", "text B"],
            model_name="model",
            account_id="acc",
            api_token="tok",
        )

    assert scores == [-1.21, 3.45]


def test_call_cloudflare_reranker_handles_top_level_response_envelope():
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "result": {"meta": {}},
        "response": [
            {"id": 0, "score": 0.002070530317723751},
            {"id": 1, "score": 0.00006332043267320842},
        ],
        "success": True,
        "errors": [],
        "messages": [],
    }

    with patch("httpx.Client.post", return_value=mock_response):
        scores = _call_cloudflare_reranker(
            query="query",
            texts=["text A", "text B"],
            model_name="@cf/baai/bge-reranker-base",
            account_id="acc",
            api_token="tok",
        )

    assert scores == [0.002070530317723751, 0.00006332043267320842]


def test_call_cloudflare_reranker_maps_out_of_order_top_level_response_ids():
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "result": {"meta": {}},
        "response": [
            {"id": 2, "score": 0.91},
            {"id": 0, "score": 0.12},
            {"id": 1, "score": 0.55},
        ],
        "success": True,
        "errors": [],
        "messages": [],
    }

    with patch("httpx.Client.post", return_value=mock_response):
        scores = _call_cloudflare_reranker(
            query="query",
            texts=["text A", "text B", "text C"],
            model_name="@cf/baai/bge-reranker-base",
            account_id="acc",
            api_token="tok",
        )

    assert scores == [0.12, 0.55, 0.91]


def test_call_cloudflare_reranker_api_http_error():
    mock_response = MagicMock()
    mock_response.status_code = 500
    mock_response.raise_for_status.side_effect = httpx.HTTPStatusError(
        "Internal Server Error", request=MagicMock(), response=mock_response
    )

    with patch("httpx.Client.post", return_value=mock_response):
        with pytest.raises(RuntimeError, match="HTTP 500"):
            _call_cloudflare_reranker(
                query="query",
                texts=["text"],
                model_name="model",
                account_id="acc",
                api_token="tok",
            )


def test_call_cloudflare_reranker_timeout():
    with patch("httpx.Client.post", side_effect=httpx.TimeoutException("Timed out")):
        with pytest.raises(RuntimeError, match="timed out"):
            _call_cloudflare_reranker(
                query="query",
                texts=["text"],
                model_name="model",
                account_id="acc",
                api_token="tok",
            )


def test_call_cloudflare_reranker_malformed_response():
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"success": True, "result": []}  # empty result for 2 texts

    with patch("httpx.Client.post", return_value=mock_response):
        with pytest.raises(RuntimeError, match="Malformed Cloudflare reranker response"):
            _call_cloudflare_reranker(
                query="query",
                texts=["text 1", "text 2"],
                model_name="model",
                account_id="acc",
                api_token="tok",
            )


def test_normalize_score():
    assert _normalize_score(0.5) == 0.5
    assert _normalize_score(0.0) == 0.0
    assert _normalize_score(1.0) == 1.0
    # Logit conversion
    assert 0.0 < _normalize_score(-2.5) < 0.5
    assert 0.5 < _normalize_score(2.5) < 1.0
