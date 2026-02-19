"""
Translator module using Google Gemini API.
Translates earnings call transcript from English to Thai.
Uses a single batched API call to minimize quota usage.
"""

import os
import re
import time
import asyncio
from typing import List, Dict
from dotenv import load_dotenv

load_dotenv()

# Speaker patterns (shared with pdf_generator)
SPEAKER_PATTERN = re.compile(
    r'^([A-Z][a-zA-Z\.\-\' ]+(?:,\s*[A-Za-z\.\-\/\' &]+)*)\s*:\s*(.*)',
)
SPEAKER_PATTERN_DASH = re.compile(
    r'^([A-Z][a-zA-Z\.\-\' ]+\s*(?:--|-|\u2013|\u2014)\s*[A-Za-z\.\-\/\' &,]+(?:\s*(?:--|-|\u2013|\u2014)\s*[A-Za-z\.\-\/\' &,]+)*)\s*:\s*(.*)',
)
SIMPLE_SPEAKER = re.compile(
    r'^((?:Conference\s+)?Operator|Moderator)\s*:\s*(.*)',
    re.IGNORECASE,
)


def parse_blocks(cleaned_text: str) -> List[Dict]:
    """Parse cleaned text into speaker blocks with dialogue."""
    blocks = []
    current_speaker = ""
    current_lines = []

    for line in cleaned_text.split('\n'):
        stripped = line.strip()
        speaker_match = None
        for pattern in [SPEAKER_PATTERN_DASH, SPEAKER_PATTERN, SIMPLE_SPEAKER]:
            speaker_match = pattern.match(stripped)
            if speaker_match:
                break

        if speaker_match:
            if current_speaker:
                blocks.append({
                    "speaker": current_speaker,
                    "english": '\n'.join(current_lines).strip(),
                })
            current_speaker = speaker_match.group(1).strip()
            rest = speaker_match.group(2).strip()
            current_lines = [rest] if rest else []
        else:
            current_lines.append(line)

    if current_speaker:
        blocks.append({
            "speaker": current_speaker,
            "english": '\n'.join(current_lines).strip(),
        })

    return blocks


async def translate_transcript(cleaned_text: str, api_key: str = None) -> Dict:
    """
    Translate earnings call transcript from English to Thai using Gemini.
    Batches ALL speaker blocks into a single API call to minimize quota usage.
    """
    import google.generativeai as genai

    key = api_key or os.getenv("GEMINI_API_KEY")
    if not key:
        raise ValueError("No Gemini API key provided.")

    genai.configure(api_key=key)
    model = genai.GenerativeModel("gemini-2.5-flash")

    blocks = parse_blocks(cleaned_text)
    if not blocks:
        return {"blocks": []}

    # Build a single prompt with all blocks marked by delimiters
    prompt_parts = [
        "Translate the following earnings call transcript from English to Thai.\n"
        "Rules:\n"
        "- Keep company names, product names, brand names, ticker symbols in English\n"
        "- Keep numbers, percentages, financial figures as-is\n"
        "- Keep technical terms (AI, AWS, CEO, CFO, etc.) in English\n"
        "- Translate naturally for Thai readers\n"
        "- IMPORTANT: The text is divided into numbered blocks with ===BLOCK N=== markers\n"
        "- Within each block, return SENTENCE-BY-SENTENCE aligned pairs\n"
        "- For each sentence pair, write the English sentence on a line starting with EN::: and the Thai on the next line starting with TH:::\n"
        "- Example format:\n"
        "===BLOCK 0===\n"
        "EN:::Hello everyone, welcome to the call.\n"
        "TH:::สวัสดีทุกท่าน ยินดีต้อนรับสู่การประชุม\n"
        "EN:::Revenue grew 12% year-over-year.\n"
        "TH:::รายได้เติบโต 12% เมื่อเทียบกับปีก่อน\n"
        "- IMPORTANT: Every EN::: line MUST be followed by a TH::: line\n"
        "- Return ONLY the aligned blocks, nothing else\n\n"
    ]

    for i, block in enumerate(blocks):
        prompt_parts.append(f"===BLOCK {i}===")
        prompt_parts.append(block["english"])

    full_prompt = '\n'.join(prompt_parts)

    # Retry logic for rate limits
    max_retries = 3
    for attempt in range(max_retries):
        try:
            response = model.generate_content(full_prompt)
            raw_output = response.text.strip()
            break
        except Exception as e:
            error_str = str(e)
            if "429" in error_str and attempt < max_retries - 1:
                wait_time = (attempt + 1) * 5
                await asyncio.sleep(wait_time)
                continue
            raise

    # Parse the response into blocks with sentence pairs
    block_data = {}
    current_block_idx = None
    current_pairs = []
    pending_en = None

    for line in raw_output.split('\n'):
        stripped = line.strip()

        block_match = re.match(r'===BLOCK (\d+)===', stripped)
        if block_match:
            if current_block_idx is not None:
                block_data[current_block_idx] = current_pairs
            current_block_idx = int(block_match.group(1))
            current_pairs = []
            pending_en = None
            continue

        if stripped.startswith('EN:::'):
            pending_en = stripped[5:].strip()
        elif stripped.startswith('TH:::') and pending_en is not None:
            thai_sent = stripped[5:].strip()
            current_pairs.append({"en": pending_en, "th": thai_sent})
            pending_en = None

    # Save the last block
    if current_block_idx is not None:
        block_data[current_block_idx] = current_pairs

    # Assemble results
    translated_blocks = []
    for i, block in enumerate(blocks):
        pairs = block_data.get(i, [])
        # Build full Thai text from pairs for audio
        full_thai = ' '.join(p["th"] for p in pairs) if pairs else "[Translation not found]"
        translated_blocks.append({
            "speaker": block["speaker"],
            "english": block["english"],
            "thai": full_thai,
            "pairs": pairs,
        })

    return {"blocks": translated_blocks}

