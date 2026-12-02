import logging
import re
from typing import List, Tuple

from app.db.models.chunk import Chunk
from app.generation.context_builder import build_context
from app.generation.llm import generate_text

logger = logging.getLogger(__name__)

_CHUNK_CITE_RE = re.compile(
    r"\s*\[(?:Chunk\s*\d+(?:\s*,\s*(?:Chunk\s*)?\d+)*|\d+(?:\s*,\s*\d+)+)\]",
    re.IGNORECASE,
)


def _clean_response_text(text: str) -> str:
    """Strip any stray internal chunk citation markers from generated text."""
    cleaned = _CHUNK_CITE_RE.sub("", text)
    return re.sub(r"[ \t]+([.,;:])", r"\1", cleaned).strip()


def generate_document_summary(
    document_name: str,
    chunks: List[Tuple[Chunk, float]],
    max_context_tokens: int = 8000,
) -> str:
    """Generate a grounded overview of a document from representative chunks."""
    if not chunks:
        raise ValueError("chunks must not be empty")

    context = build_context(chunks, max_tokens=max_context_tokens)
    if not context:
        raise ValueError("No usable document context was found")

    prompt = """You are a helpful assistant summarizing a PDF for the user.

Document name: {document_name}

Rules:
- Base the summary only on the supplied document evidence.
- Describe the document's purpose, main topics, and key takeaways clearly.
- Write naturally in clear, concise prose or bullet points, like a helpful chatbot.
- Do NOT include chunk IDs, [Chunk ...], bracketed reference numbers, or internal metadata.
- Do not invent facts or use outside knowledge.
- If the excerpt is incomplete, mention that briefly without technical jargon.

Document evidence:
{context}

Provide a clear overview of what this PDF is about:""".format(
        document_name=document_name,
        context=context,
    )

    return _clean_response_text(
        generate_text(
            prompt=prompt,
            temperature=0.2,
            max_output_tokens=1024,
        )
    )


def generate_answer(
    query: str,
    chunks: List[Tuple[Chunk, float]],
    max_context_tokens: int = 6000,
) -> str:
    """Generate an evidence-grounded answer from retrieved chunks."""
    if not query or not query.strip():
        raise ValueError("query must not be empty")

    if not chunks:
        return (
            "I couldn't find relevant evidence in this document "
            "to answer your question."
        )

    context = build_context(chunks, max_tokens=max_context_tokens)

    if not context:
        return (
            "I couldn't find relevant evidence in this document "
            "to answer your question."
        )

    prompt = """You are a helpful, clear document assistant.

Answer the user's question using only the information in the supplied document excerpts.

Rules:
- Do not invent facts or use outside knowledge.
- If the document does not contain enough information to answer, say so clearly and briefly.
- Write naturally in clear, well-structured prose or bullet points, like a helpful chatbot.
- Do NOT include chunk IDs, [Chunk ...], bracketed reference numbers, or internal metadata.
- Give a direct, easy-to-read answer.

Document evidence:
{context}

User question:
{query}

Answer:""".format(
        context=context,
        query=query.strip(),
    )

    return _clean_response_text(
        generate_text(
            prompt=prompt,
            temperature=0.1,
            max_output_tokens=1024,
        )
    )