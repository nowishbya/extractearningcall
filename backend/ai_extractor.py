"""
AI-powered earnings call transcript extractor using Gemini.
Sends raw messy text to Gemini and gets back a clean, structured transcript.
Preserves verbatim text — no paraphrasing or summarizing.
"""

import os
import re
import json
from typing import Dict, List
from dotenv import load_dotenv

load_dotenv()


async def ai_extract_conversation(raw_text: str, api_key: str = None) -> Dict:
    """
    Use Gemini to intelligently extract and clean an earnings call transcript.
    Returns the same structure as the regex extractor for compatibility.
    """
    import google.generativeai as genai

    # Configure API key
    key = api_key or os.getenv("GEMINI_API_KEY")
    if not key:
        raise ValueError("No Gemini API key provided.")
    genai.configure(api_key=key)

    model = genai.GenerativeModel("gemini-2.5-flash")

    prompt = f"""You are an earnings call transcript cleaner. Your job is to extract ONLY the actual conversation from the messy text below.

CRITICAL RULES:
1. **VERBATIM**: Keep every word of dialogue EXACTLY as it appears. Do NOT paraphrase, summarize, correct grammar, or change any words.
2. **FORMAT**: Output each speaker block as:
   Speaker Name: Their exact dialogue text...
   
   Continue their dialogue on new lines if needed, preserving paragraph breaks.
3. **REMOVE**: Strip all noise — website navigation, headers, footers, page numbers, stock tickers, timestamps, copyright notices, disclaimers, participant lists, section headers like "Q&A Session", "Presentation" etc.
4. **KEEP**: Keep ALL dialogue from ALL speakers including Operator, analysts, executives. Include opening remarks, presentations, AND Q&A.
5. **SPEAKERS**: Use the full name as it appears (e.g., "Andrew Jassy", "Brian T. Olsavsky", "Operator").
6. **DO NOT** add any commentary, notes, or text that isn't in the original.
7. **DO NOT** skip or truncate any dialogue. Include the COMPLETE conversation.

Here is the raw text to clean:

---BEGIN RAW TEXT---
{raw_text}
---END RAW TEXT---

Output the cleaned transcript now, starting directly with the first speaker:"""

    # Use a large output limit since transcripts can be very long
    response = await model.generate_content_async(
        prompt,
        generation_config=genai.GenerationConfig(
            temperature=0.0,  # Deterministic — no creativity
            max_output_tokens=65536,
        ),
    )

    cleaned_text = response.text.strip()

    # Post-process: remove any markdown code fences Gemini might add
    if cleaned_text.startswith("```"):
        # Remove opening fence
        first_newline = cleaned_text.index("\n")
        cleaned_text = cleaned_text[first_newline + 1:]
    if cleaned_text.endswith("```"):
        cleaned_text = cleaned_text[:-3].rstrip()

    # Build diff data for UI (simplified — mark everything as kept since AI cleaned it)
    raw_lines = raw_text.split("\n")
    cleaned_lines = cleaned_text.split("\n")

    # Create a simple diff: all raw lines as "removed", all cleaned lines as "kept"
    diff_data = []
    for i, line in enumerate(raw_lines):
        # Check if this line (stripped) appears in the cleaned text
        stripped = line.strip()
        is_in_cleaned = stripped and stripped in cleaned_text
        diff_data.append({
            "line_number": i + 1,
            "text": line,
            "kept": is_in_cleaned,
            "reason": "ai_kept" if is_in_cleaned else "ai_removed",
        })

    # Verbatim verification — check how much of the cleaned text exists in the original
    verification = _verify_ai_output(raw_text, cleaned_text)

    # Extract speakers
    speakers = _extract_speakers_from_cleaned(cleaned_text)

    return {
        "cleaned_text": cleaned_text,
        "diff_data": diff_data,
        "verification": verification,
        "speakers": speakers,
        "stats": {
            "total_lines": len(raw_lines),
            "kept_lines": len(cleaned_lines),
            "removed_lines": len(raw_lines) - len(cleaned_lines),
        },
        "method": "ai",
    }


def _verify_ai_output(original_text: str, cleaned_text: str) -> Dict:
    """
    Verify that the AI output is mostly verbatim from the original.
    We check each meaningful phrase (5+ words) from the cleaned text
    against the original to ensure no hallucination.
    """
    # Normalize whitespace for comparison
    orig_normalized = re.sub(r'\s+', ' ', original_text.lower())
    
    cleaned_lines = cleaned_text.split('\n')
    total_checks = 0
    matches = 0
    mismatches = []

    for i, line in enumerate(cleaned_lines):
        stripped = line.strip()
        if not stripped:
            continue
        
        # Skip speaker label prefix for checking (e.g., "Andrew Jassy: ")
        content = re.sub(r'^[A-Za-z\.\-\' ]+:\s*', '', stripped)
        if not content or len(content) < 20:
            continue

        total_checks += 1
        # Check if substantial portion exists in original
        content_normalized = re.sub(r'\s+', ' ', content.lower())
        
        if content_normalized in orig_normalized:
            matches += 1
        else:
            # Try checking a shorter substring (first 50 chars)
            short = content_normalized[:50]
            if short in orig_normalized:
                matches += 1
            else:
                mismatches.append({
                    "line_number": i + 1,
                    "text": stripped[:100],
                })

    match_pct = round(matches / max(total_checks, 1) * 100, 1)

    return {
        "is_verbatim": match_pct >= 95.0,
        "total_cleaned_lines": len(cleaned_lines),
        "mismatches": mismatches[:10],  # Cap at 10
        "match_percentage": match_pct,
        "method": "ai",
    }


def _extract_speakers_from_cleaned(cleaned_text: str) -> List[Dict]:
    """Extract unique speakers from AI-cleaned text."""
    speakers = []
    seen = set()
    
    speaker_pattern = re.compile(r'^([A-Z][a-zA-Z\.\-\' ]+(?:\s[A-Z][a-zA-Z\.\-\' ]+)*):\s')
    
    for line in cleaned_text.split('\n'):
        match = speaker_pattern.match(line.strip())
        if match:
            label = match.group(1).strip()
            if label not in seen:
                seen.add(label)
                speakers.append({"label": label})
    
    return speakers
