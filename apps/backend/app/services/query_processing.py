"""Query normalization and decomposition helpers."""

from __future__ import annotations

import re
import string


PUNCT_TRANSLATION_TABLE = str.maketrans({character: " " for character in string.punctuation})


def normalize_whitespace(text: str) -> str:
    """Normalize whitespace in a query string.

    Args:
        text: The raw query text supplied by the caller.

    Returns:
        str: A trimmed string with repeated whitespace collapsed.
    """

    return " ".join(text.strip().split())


def rewrite_query(text: str) -> str:
    """Apply lightweight deterministic query rewriting.

    Args:
        text: The normalized query text.

    Returns:
        str: A rewritten query with starter synonym expansion.
    """

    rewritten = normalize_whitespace(text.lower())
    synonyms = {
        "kb": "knowledge base",
        "rag": "retrieval augmented generation",
        "doc": "document",
        "docs": "documents",
    }
    for source, replacement in synonyms.items():
        rewritten = re.sub(rf"\b{re.escape(source)}\b", replacement, rewritten)
    return rewritten


def tokenize_text(text: str) -> list[str]:
    """Tokenize text into lowercase alphanumeric tokens.

    Args:
        text: The input text to tokenize.

    Returns:
        list[str]: A list of lowercase tokens.
    """

    sanitized = rewrite_query(text).translate(PUNCT_TRANSLATION_TABLE)
    return [token for token in sanitized.split() if token]


def decompose_complex_question(question: str) -> list[str]:
    """Split a complex question into bounded subqueries.

    Args:
        question: The normalized question text.

    Returns:
        list[str]: A bounded list of subqueries suitable for read-only retrieval.
    """

    lowered_question = rewrite_query(question)
    if " and " in lowered_question:
        return [part.strip() for part in lowered_question.split(" and ") if part.strip()]
    if "compare" in lowered_question:
        return [lowered_question, lowered_question.replace("compare", "differences between", 1)]
    if "difference" in lowered_question:
        return [lowered_question, "summary " + lowered_question]
    return [lowered_question]
