
import os
import re
from typing import Dict
from dotenv import load_dotenv
from cache_manager import cache_manager
from rate_limiter import with_retry_and_rate_limit

# Use appropriate client
try:
    from google import genai
    from google.genai import types
    NEW_CLIENT = True
except ImportError:
    import google.generativeai as genai
    NEW_CLIENT = False

load_dotenv()

SYSTEM_PROMPT = """You are a helpful financial tutor. 
Your task is to summarize the Q&A section of an earnings call transcript.
Explain the key questions and answers as if you are explaining to an 18-year-old student who understands basic economics but not complex financial jargon.
Focus on:
1. What was the main concern or question?
2. How did the company respond? (Confidence, specific numbers, future outlook)
3. Keep it simple, clear, and engaging.

Format the output in Markdown with bullet points or short paragraphs.
If there is no Q&A section, return "No Q&A section found to explain."
"""

def extract_qa_section(text: str) -> str:
    """Heuristic to find Q&A section start."""
    # Common patterns for Q&A start
    patterns = [
        r"(?:Question-and-Answer Session|Questions and Answers|Q&A|Operator\s+Instructions)",
        r"(?:ladies and gentlemen.*?instructions)",
        r"(?:floor is open for questions)",
    ]
    
    for p in patterns:
        match = re.search(p, text, re.IGNORECASE)
        if match:
            return text[match.start():]
            
    # Fallback: look for the last 1/3 of text if "Operator" appears significantly
    # or just return the whole text if we can't find a distinct break (Gemini can handle it)
    return text

@with_retry_and_rate_limit(max_retries=3)
async def _call_gemini_qa_explain(api_key: str, qa_text: str) -> str:
    """Make API call to Gemini for Q&A explanation (with rate limiting and retry)."""
    if NEW_CLIENT:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model="gemini-2.0-flash",
            contents=[SYSTEM_PROMPT, f"Here is the transcript:\n\n{qa_text}"],
            config=types.GenerateContentConfig(
                temperature=0.7,
            )
        )
        return response.text
    else:
        genai.configure(api_key=api_key)
        model = genai.GenerativeModel('gemini-2.0-flash')
        response = model.generate_content(
            f"{SYSTEM_PROMPT}\n\nHere is the transcript:\n\n{qa_text}"
        )
        return response.text


async def explain_qa(transcript_text: str, api_key: str = None) -> Dict[str, str]:
    """
    Summarizes Q&A section using Gemini with ELI18 persona (async with rate limiting).
    """
    qa_text = extract_qa_section(transcript_text)

    # Check text length / truncation if needed
    if len(qa_text) > 50000: # Primitive truncation
        qa_text = qa_text[:50000] + "...(truncated)"

    if not api_key:
        api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        return {"error": "API Key is missing."}

    # Check cache first
    cached_summary = await cache_manager.get_gemini_response(
        SYSTEM_PROMPT + qa_text,
        model="gemini-2.0-flash"
    )
    if cached_summary:
        return {"summary": cached_summary}

    try:
        summary = await _call_gemini_qa_explain(api_key, qa_text)

        # Cache the result
        await cache_manager.set_gemini_response(
            SYSTEM_PROMPT + qa_text,
            summary,
            model="gemini-2.0-flash",
            ttl_hours=168  # 7 days
        )

        return {"summary": summary}

    except Exception as e:
        return {"error": str(e)}
