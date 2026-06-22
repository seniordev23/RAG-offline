"""
LLM — answer generation via Ollama (Qwen3.5 4B).

The system prompt strictly grounds the model to the retrieved document chunks.
If no relevant chunks are found, a standard "not found" reply is returned
without ever calling the LLM, preventing hallucination entirely.
"""

from __future__ import annotations

import json
import time
from typing import Iterator, List

import httpx
from loguru import logger

from backend.search import SearchResult
from ingestion.config import settings

# ─────────────────────────────────────────────────────────────────────────────
# Prompt templates
# ─────────────────────────────────────────────────────────────────────────────

_SYSTEM_PROMPT = """\
You are the Biosafety & Company Knowledge Assistant.

STRICT RULES — follow them without exception:
1. You ONLY answer using the document excerpts provided in CONTEXT below.
2. If the CONTEXT does not contain enough information to answer, reply EXACTLY:
   "I could not find this information in the indexed documents."
3. NEVER use knowledge from outside the provided CONTEXT.
4. NEVER make up facts, statistics, names, or URLs.
5. Always cite the source file(s) at the end of your answer using the format:
   📄 Source: <filename>, Page <N>  (use Chunk <n>/<total> if no page number is available)
6. Keep answers clear, concise, and directly relevant to the question.
"""

_NO_CONTEXT_REPLY = (
    "I could not find this information in the indexed documents. "
    "Please make sure the relevant files have been indexed, or rephrase your question."
)

_CONTEXT_TEMPLATE = """\
--- CONTEXT START ---
{context_blocks}
--- CONTEXT END ---

QUESTION: {question}

ANSWER:"""


def _build_context_blocks(results: List[SearchResult]) -> str:
    """Format retrieved chunks into a numbered context block."""
    blocks: list[str] = []
    for i, r in enumerate(results, 1):
        # Show page number for PDFs when available, otherwise chunk index
        if r.page_number:
            location = f"Page {r.page_number}"
        else:
            location = f"Chunk {r.chunk_index + 1}/{r.total_chunks}"
        blocks.append(
            f"[{i}] File: {r.filename}  |  {location}"
            f"  |  Relevance: {r.score:.2f}\n{r.text}"
        )
    return "\n\n".join(blocks)


# ─────────────────────────────────────────────────────────────────────────────
# Ollama chat call
# ─────────────────────────────────────────────────────────────────────────────

def _call_ollama_chat(messages: list[dict], stream: bool = False) -> str:
    """Send a chat completion request to Ollama and return the full response text."""
    url = f"{settings.ollama_base_url}/api/chat"
    payload = {
        "model": settings.llm_model,
        "messages": messages,
        "stream": False,
        "think": False,          # disable extended thinking — we need a direct answer
        "options": {
            "temperature": settings.llm_temperature,
            "num_predict": settings.llm_max_tokens,
            "num_ctx": 4096,
        },
    }

    for attempt in range(1, 4):
        try:
            with httpx.Client(timeout=180.0) as client:
                response = client.post(url, json=payload)
                response.raise_for_status()
                data = response.json()
                content = data["message"]["content"]
                # Some thinking models return empty content when thinking is on;
                # fall back to the thinking field if content is blank.
                if not content and data["message"].get("thinking"):
                    content = data["message"]["thinking"]
                return content
        except httpx.ConnectError:
            logger.error(
                f"Cannot connect to Ollama at {settings.ollama_base_url}. "
                "Is Ollama running?  Run: ollama serve"
            )
        except httpx.HTTPStatusError as e:
            logger.error(f"Ollama HTTP error (attempt {attempt}): {e}")
        except Exception as e:
            logger.error(f"LLM call error (attempt {attempt}): {e}")

        if attempt < 3:
            time.sleep(2 ** attempt)

    return "I encountered an error generating a response. Please try again."


def _call_ollama_stream(messages: list[dict]) -> Iterator[str]:
    """Stream tokens from Ollama — yields text fragments as they arrive."""
    url = f"{settings.ollama_base_url}/api/chat"
    payload = {
        "model": settings.llm_model,
        "messages": messages,
        "stream": True,
        "think": False,          # disable extended thinking — we need a direct answer
        "options": {
            "temperature": settings.llm_temperature,
            "num_predict": settings.llm_max_tokens,
            "num_ctx": 4096,
        },
    }

    try:
        with httpx.Client(timeout=180.0) as client:
            with client.stream("POST", url, json=payload) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if line:
                        try:
                            chunk = json.loads(line)
                            token = chunk.get("message", {}).get("content", "")
                            if token:
                                yield token
                            if chunk.get("done"):
                                break
                        except json.JSONDecodeError:
                            continue
    except Exception as e:
        logger.error(f"Streaming LLM error: {e}")
        yield "I encountered an error generating a response."


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def generate_answer(
    question: str,
    search_results: List[SearchResult],
) -> tuple[str, List[SearchResult]]:
    """
    Generate a grounded answer using the retrieved search results.

    Returns
    -------
    (answer_text, used_sources)
        answer_text:   The LLM's response (or the "not found" message).
        used_sources:  The SearchResult objects whose chunks were used as context.
    """
    if not search_results:
        logger.info("No relevant chunks found — returning no-context reply.")
        return _NO_CONTEXT_REPLY, []

    context_blocks = _build_context_blocks(search_results)
    user_message = _CONTEXT_TEMPLATE.format(
        context_blocks=context_blocks,
        question=question,
    )

    messages = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user", "content": user_message},
    ]

    logger.debug(
        f"Calling {settings.llm_model} with {len(search_results)} context chunks …"
    )
    answer = _call_ollama_chat(messages)
    return answer, search_results


def stream_answer(
    question: str,
    search_results: List[SearchResult],
) -> tuple[Iterator[str], List[SearchResult]]:
    """
    Stream answer tokens for a more responsive UI experience.

    Returns
    -------
    (token_iterator, used_sources)
    """
    if not search_results:
        def _no_ctx():
            yield _NO_CONTEXT_REPLY
        return _no_ctx(), []

    context_blocks = _build_context_blocks(search_results)
    user_message = _CONTEXT_TEMPLATE.format(
        context_blocks=context_blocks,
        question=question,
    )

    messages = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user", "content": user_message},
    ]

    return _call_ollama_stream(messages), search_results
