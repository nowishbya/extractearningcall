"""
Vocab Explainer module using Google Gemini API.
Explains financial/technical terms simply — "explain like I'm 18".
"""

import os
import re
from typing import List, Dict
from dotenv import load_dotenv
from cache_manager import cache_manager
from rate_limiter import with_retry_and_rate_limit

load_dotenv()


@with_retry_and_rate_limit(max_retries=3)
async def _call_gemini_explain(model, prompt: str) -> str:
    """Make API call to Gemini for term explanation (with rate limiting and retry)."""
    response = model.generate_content(prompt)
    return response.text.strip()


async def explain_term(term: str, context: str = "", api_key: str = None) -> dict:
    """
    Explain a term using Gemini, with optional surrounding context.
    Returns both English and Thai explanations.
    """
    import google.generativeai as genai

    # Check cache first
    cached_explanation = await cache_manager.get_vocab_explanation(term, context)
    if cached_explanation:
        return cached_explanation

    key = api_key or os.getenv("GEMINI_API_KEY")
    if not key:
        raise ValueError("No Gemini API key provided.")

    prompt = (
        f"Explain the term \"{term}\" simply, like you're explaining to an 18-year-old.\n"
        f"This term appeared in a corporate earnings call.\n"
    )
    if context:
        prompt += f"Context: \"{context}\"\n"
    prompt += (
        "\nRules:\n"
        "- Keep it under 2-3 sentences\n"
        "- Use simple language, avoid jargon\n"
        "- If it's an acronym, spell it out\n"
        "- Give a real-world analogy if helpful\n"
        "\nReturn in this exact format:\n"
        "EN: <english explanation>\n"
        "TH: <thai explanation>\n"
    )

    # Configure and call API with rate limiting
    genai.configure(api_key=key)
    model = genai.GenerativeModel("gemini-2.0-flash")

    raw = await _call_gemini_explain(model, prompt)

    # Parse EN/TH lines
    explanation_en = ""
    explanation_th = ""
    for line in raw.split("\n"):
        line = line.strip()
        if line.startswith("EN:"):
            explanation_en = line[3:].strip()
        elif line.startswith("TH:"):
            explanation_th = line[3:].strip()

    # Fallback if parsing fails
    if not explanation_en:
        explanation_en = raw
    if not explanation_th:
        explanation_th = ""

    result = {
        "term": term,
        "explanation_en": explanation_en,
        "explanation_th": explanation_th,
    }

    # Cache the explanation
    await cache_manager.set_vocab_explanation(
        term,
        result,
        context=context,
        ttl_hours=2160  # 90 days
    )

    return result


@with_retry_and_rate_limit(max_retries=3)
async def _call_gemini_explain_batch(model, prompt: str) -> str:
    """Make API call to Gemini for batch term explanations (with rate limiting and retry)."""
    response = model.generate_content(prompt)
    return response.text.strip()


async def explain_terms_batch(terms: List[Dict[str, str]], api_key: str = None) -> List[Dict]:
    """
    Explain multiple terms in a single API call for efficiency.

    Args:
        terms: List of dicts with "term" and optional "context" keys
               [{"term": "EBITDA", "context": "grew 15%"}, ...]
        api_key: Optional Gemini API key

    Returns:
        List of explanation dicts:
        [{"term": "EBITDA", "explanation_en": "...", "explanation_th": "..."}, ...]
    """
    import google.generativeai as genai

    if not terms:
        return []

    # Check which terms are already cached
    results = []
    uncached_terms = []
    uncached_indices = []

    for i, item in enumerate(terms):
        term = item["term"]
        context = item.get("context", "")

        cached = await cache_manager.get_vocab_explanation(term, context)
        if cached:
            results.append((i, cached))
        else:
            uncached_terms.append(item)
            uncached_indices.append(i)

    # If all terms were cached, return early
    if not uncached_terms:
        return [r[1] for r in sorted(results, key=lambda x: x[0])]

    # Build batch prompt for uncached terms
    key = api_key or os.getenv("GEMINI_API_KEY")
    if not key:
        raise ValueError("No Gemini API key provided.")

    prompt_parts = [
        "Explain the following financial/technical terms simply (like to an 18-year-old).\n"
        "These terms appeared in corporate earnings calls.\n"
        "For each term, provide:\n"
        "- EN: English explanation (2-3 sentences, simple language)\n"
        "- TH: Thai explanation\n\n"
    ]

    for i, item in enumerate(uncached_terms):
        prompt_parts.append(f"===TERM {i}===")
        prompt_parts.append(f"Term: {item['term']}")
        if item.get("context"):
            prompt_parts.append(f"Context: {item['context']}")
        prompt_parts.append("")

    prompt_parts.append("\nReturn explanations in this format:")
    prompt_parts.append("===TERM 0===")
    prompt_parts.append("EN: <explanation>")
    prompt_parts.append("TH: <explanation>")
    prompt_parts.append("")

    full_prompt = '\n'.join(prompt_parts)

    # Configure and call API
    genai.configure(api_key=key)
    model = genai.GenerativeModel("gemini-2.0-flash")

    raw_output = await _call_gemini_explain_batch(model, full_prompt)

    # Parse batch response
    batch_results = []
    current_idx = None
    current_en = ""
    current_th = ""

    for line in raw_output.split('\n'):
        stripped = line.strip()

        match = re.match(r'===TERM (\d+)===', stripped)
        if match:
            # Save previous term
            if current_idx is not None and current_en:
                term_info = uncached_terms[current_idx]
                explanation = {
                    "term": term_info["term"],
                    "explanation_en": current_en,
                    "explanation_th": current_th,
                }
                batch_results.append(explanation)

                # Cache it
                await cache_manager.set_vocab_explanation(
                    term_info["term"],
                    explanation,
                    context=term_info.get("context", ""),
                    ttl_hours=2160
                )

            current_idx = int(match.group(1))
            current_en = ""
            current_th = ""
        elif stripped.startswith("EN:"):
            current_en = stripped[3:].strip()
        elif stripped.startswith("TH:"):
            current_th = stripped[3:].strip()

    # Save last term
    if current_idx is not None and current_en:
        term_info = uncached_terms[current_idx]
        explanation = {
            "term": term_info["term"],
            "explanation_en": current_en,
            "explanation_th": current_th,
        }
        batch_results.append(explanation)

        # Cache it
        await cache_manager.set_vocab_explanation(
            term_info["term"],
            explanation,
            context=term_info.get("context", ""),
            ttl_hours=2160
        )

    # Combine cached and newly fetched results in original order
    for i, explanation in zip(uncached_indices, batch_results):
        results.append((i, explanation))

    # Sort by original index and return
    return [r[1] for r in sorted(results, key=lambda x: x[0])]
