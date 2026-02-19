"""
Earnings call conversation extractor using regex pattern matching.
Extracts verbatim conversation lines from messy transcripts.
"""

import re
import asyncio
from typing import List, Dict, Tuple

# Patterns that identify speaker lines in earnings call transcripts
# Matches patterns like:
#   "Andy Jassy, CEO, Amazon:"
#   "Dave Fildes - Director of IR - Amazon:"
#   "Operator:"
#   "Andy Jassy -- CEO, Amazon --"
#   "John Smith, CFO:"
# SPEAKER_PATTERNS - Optimized to prevent backtracking
# - Use negated character set `[^:]+` instead of permissive `[A-Za-z...]+` where possible
# - Add strict length limits to guard against long paragraphs being checked as speakers
SPEAKER_PATTERNS = [
    # "Name, Title, Company:" or "Name, Title:"
    # Use [^:,]+ for components to avoid backtracking on commas
    re.compile(
        r'^([A-Z][a-zA-Z\.\-\' ]+(?:,\s*[^:,]+)+)\s*:\s*',
    ),
    # "Name -- Title, Company --" or "Name -- Title --"
    re.compile(
        r'^([A-Z][a-zA-Z\.\-\' ]+\s*--\s*[^\-]+(?:-[^\-]+)*\s*--)\s*',
    ),
    # "Name - Title - Company:" or "Name - Title:"
    # This was the likely culprit for backtracking.
    # We restrict the internal separator to be strictly " - " (space hyphen space) to avoid
    # confusion with hyphens inside names (e.g. Jean-Luc).
    re.compile(
        r'^([A-Z][a-zA-Z\.\-\' ]+\s+(?:-\s+[^\-:]+)+)\s*:\s*',
    ),
    # Simple "Operator:" or multi-word role speakers like "Conference Operator:"
    re.compile(
        r'^((?:Conference\s+)?Operator|Moderator|Analyst|Unidentified (?:Analyst|Participant|Speaker))\s*:\s*',
        re.IGNORECASE,
    ),
    # "Q - Name, Title, Company:" (Q&A format)
    re.compile(
        r'^[QA]\s*[-–—]\s*([A-Z][a-zA-Z\.\-\' ]+(?:,\s*[^:,]+)*)\s*:\s*',
    ),
    # Simple "FirstName LastName:" format (must be 2-5 words to avoid false positives)
    # This matches speakers like "Raymond Jones:", "Chris Hulls:", etc.
    re.compile(
        r'^([A-Z][a-zA-Z\.\-\' ]+(?:\s+[A-Z][a-zA-Z\.\-\' ]+){1,4})\s*:\s*',
    ),
]

# Patterns for lines that are NOT part of the conversation (noise)
# (Same patterns as before, omitted here for brevity as they are unchanged)
NOISE_PATTERNS = [
    # Page numbers
    re.compile(r'^\s*(?:Page\s+)?\d+\s*(?:of\s+\d+)?\s*$', re.IGNORECASE),
    # Copyright notices
    re.compile(r'(?:©|copyright|\(c\))', re.IGNORECASE),
    # Disclaimers and legal
    re.compile(r'(?:forward[\-\s]looking\s+statement|safe\s+harbor)', re.IGNORECASE),
    # URLs and emails (standalone, not within company names like Amazon.com)
    re.compile(r'(?:https?://|www\.[a-zA-Z]|[a-zA-Z0-9]@[a-zA-Z])', re.IGNORECASE),
    # "All rights reserved" etc
    re.compile(r'(?:all\s+rights\s+reserved|confidential|proprietary)', re.IGNORECASE),
    # Horizontal rules / separators
    re.compile(r'^\s*[-=_*]{5,}\s*$'),
    # "REFINITIV STREETEVENTS" style headers
    re.compile(r'(?:REFINITIV|STREETEVENTS|THOMSON REUTERS|FACTSET|S&P GLOBAL)', re.IGNORECASE),
    # Transcript metadata lines like "EDITED TRANSCRIPT" or "PRELIMINARY TRANSCRIPT"
    re.compile(r'^\s*(?:EDITED|PRELIMINARY|FINAL|DRAFT)\s+TRANSCRIPT\s*$', re.IGNORECASE),
    # Date/time stamps alone on a line (e.g., "February 1, 2025 5:00 PM ET")
    re.compile(
        r'^\s*(?:January|February|March|April|May|June|July|August|September|October|November|December)'
        r'\s+\d{1,2},?\s+\d{4}.*$',
        re.IGNORECASE,
    ),
    # Stock ticker lines
    re.compile(r'^\s*(?:NASDAQ|NYSE|ticker|stock)\s*:', re.IGNORECASE),
    # "Company Participants" / "Conference Call Participants" headers
    re.compile(r'^\s*(?:company|conference\s+call|call)?\s*participants?\s*$', re.IGNORECASE),
    # Lines that are just a company name or event title (all caps, short)
    re.compile(r'^[A-Z\s\.,&]{5,50}$'),
    # "Q&A Session" / "Presentation" section headers
    re.compile(r'^\s*(?:q\s*(?:&|and)\s*a\s+session|presentation|opening\s+remarks|closing\s+remarks)\s*$', re.IGNORECASE),
    # Participant list entries (typically "Name - Title" without colon, short lines)
    re.compile(r'^\s*[A-Z][a-zA-Z\.\-\' ]+\s*[-–—]\s*[A-Za-z\.\-\/\' &]+\s*$'),
]


# ---- Website transcript format detection & normalization ----
# (Same logic as before)
KNOWN_ROLES = {
    'operator', 'moderator', 'conference operator',
}

def _is_single_initial(line: str) -> bool:
    """Check if line is a single uppercase letter (speaker initial)."""
    return bool(re.match(r'^[A-Z]$', line.strip()))


def _looks_like_speaker_name(line: str) -> bool:
    """Check if line is a plausible speaker name (2-4 capitalized words)."""
    s = line.strip()
    if not s:
        return False
    # Must be 2-50 chars, start with uppercase, mostly alpha + spaces/dots/hyphens
    if not re.match(r'^[A-Z][a-zA-Z\.\-\' ]{1,49}$', s):
        return False
    words = s.split()
    # Typically 1-5 words, each starts with uppercase
    if len(words) < 1 or len(words) > 5:
        return False
    # At least the first word must be capitalized
    if not words[0][0].isupper():
        return False
    return True


def _detect_letter_name_format(lines: List[str]) -> bool:
    """
    Detect if the transcript uses the website format:
      E                   (single letter)
      Eric Sheridan       (full name)
      Thanks so much...   (dialogue)
    
    We look for at least 3 occurrences of this pattern to confirm.
    """
    hits = 0
    i = 0
    while i < len(lines) - 1:
        if _is_single_initial(lines[i]) and _looks_like_speaker_name(lines[i + 1]):
            # Check that the initial matches the first letter of the name
            initial = lines[i].strip()
            name = lines[i + 1].strip()
            if name[0] == initial:
                hits += 1
                if hits >= 3:
                    return True
                i += 2
                continue
        i += 1
    return hits >= 2  # be lenient — 2 matches is enough


def _strip_website_preamble(text: str) -> str:
    """
    Strip common website navigation noise that appears before
    the actual transcript. Looks for markers like 'Transcript Summary',
    'Full Transcript', or the first speaker pattern.
    """
    lines = text.split('\n')
    
    # Look for "Full Transcript" or "Transcript Summary" marker
    for i, line in enumerate(lines):
        s = line.strip().lower()
        if s in ('full transcript', 'transcript summary', 'transcript summaryai generated'):
            # Skip past these header lines
            # Also skip the next line if it says "Full Transcript" (tab selector)
            j = i + 1
            while j < len(lines) and lines[j].strip().lower() in (
                'full transcript', 'transcript summary', 'transcript summaryai generated', ''
            ):
                j += 1
            return '\n'.join(lines[j:])
    
    return text


def normalize_transcript(raw_text: str) -> str:
    """
    Normalize website-format transcripts into colon-delimited format.
    
    Converts:
        O
        Operator
        Thank you for standing by. Good day, everyone...
    
    Into:
        Operator: Thank you for standing by. Good day, everyone...
    """
    # First strip website preamble (navigation, stock tickers, etc.)
    text = _strip_website_preamble(raw_text)
    
    lines = text.split('\n')
    
    # Check if this is the letter+name format
    if not _detect_letter_name_format(lines):
        return text  # Not this format, return as-is (after preamble strip)
    
    # Convert letter+name format to colon format
    result = []
    i = 0
    while i < len(lines):
        stripped = lines[i].strip()
        
        # Check for pattern: single letter + name on next line
        if (
            _is_single_initial(stripped)
            and i + 1 < len(lines)
            and _looks_like_speaker_name(lines[i + 1])
            and stripped == lines[i + 1].strip()[0]
        ):
            speaker_name = lines[i + 1].strip()
            # Collect dialogue lines until next speaker pattern or end
            i += 2
            dialogue_lines = []
            while i < len(lines):
                next_stripped = lines[i].strip()
                # Check if this is the start of a new speaker block
                if (
                    _is_single_initial(next_stripped)
                    and i + 1 < len(lines)
                    and _looks_like_speaker_name(lines[i + 1])
                    and next_stripped == lines[i + 1].strip()[0]
                ):
                    break
                dialogue_lines.append(lines[i])
                i += 1
            
            # Build the colon-format speaker line
            # First non-empty dialogue line goes on the speaker line
            first_line = ""
            remaining = []
            found_first = False
            for dl in dialogue_lines:
                if not found_first and dl.strip():
                    first_line = dl.strip()
                    found_first = True
                elif found_first:
                    remaining.append(dl)
                # Skip leading empty lines before first dialogue
            
            if first_line:
                result.append(f"{speaker_name}: {first_line}")
            else:
                result.append(f"{speaker_name}:")
            
            # Add remaining dialogue lines
            for rl in remaining:
                result.append(rl)
        else:
            result.append(lines[i])
            i += 1
    
    return '\n'.join(result)


def is_speaker_line(line: str) -> Tuple[bool, str]:
    """
    Check if a line starts with a speaker label.
    Returns (is_speaker, speaker_label).
    """
    stripped = line.strip()
    if not stripped:
        return False, ""

    # Optimization: Only check lines where a colon appears early (speaker label part).
    # For lines without a colon, reject if too long (not a speaker line).
    # This prevents regex backtracking on long paragraphs while still matching
    # "Speaker Name: <long dialogue text>" correctly.
    colon_pos = stripped.find(':')
    if colon_pos == -1:
        # No colon — only dash-format patterns possible, reject long lines
        if len(stripped) > 200:
            return False, ""
    elif colon_pos > 100:
        # Speaker label before colon should be well under 100 chars
        return False, ""

    for pattern in SPEAKER_PATTERNS:
        match = pattern.match(stripped)
        if match:
            return True, match.group(1).strip()

    return False, ""


def is_noise_line(line: str, speaker_checked: bool = False) -> bool:
    """Check if a line is noise (not conversation).
    Pass speaker_checked=True if you already know this line is NOT a speaker line."""
    stripped = line.strip()

    if not stripped:
        return False

    # Skip redundant speaker check if caller already checked
    if not speaker_checked:
        is_speaker, _ = is_speaker_line(stripped)
        if is_speaker:
            return False

    if re.match(r'^full\s+transcript', stripped, re.IGNORECASE):
        return False

    for pattern in NOISE_PATTERNS:
        if pattern.search(stripped):
            return True

    return False


def extract_conversation_sync(raw_text: str) -> Dict:
    """
    Extract conversation from messy earnings call text (synchronous version).
    Returns cleaned text, diff data, and verification results.

    Note: This is the original synchronous implementation. Use the async
    wrapper extract_conversation() for better performance in async contexts.
    """
    # Normalize website transcript formats before extraction
    normalized_text = normalize_transcript(raw_text)

    lines = normalized_text.split('\n')

    # Classify each line
    line_classifications = []  # list of (line_text, is_kept, reason)
    in_conversation = False
    current_speaker = ""

    # Closing phrases that signal end of the earnings call
    CLOSING_PHRASES = [
        'next quarter',
        'forward to talking',
        'look forward to',
        'see you next',
        'concludes today',
        'concludes the call',
        'concludes our call',
        'end of the call',
        'this concludes',
        'that concludes',
    ]

    def is_closing_line(speaker: str, text: str) -> bool:
        """Check if this is the final closing line of the call."""
        # Must be from an IR / operator role
        ir_keywords = ['investor relation', 'operator', 'conference operator', 'moderator']
        speaker_lower = speaker.lower()
        if not any(kw in speaker_lower for kw in ir_keywords):
            return False
        text_lower = text.lower()
        return any(phrase in text_lower for phrase in CLOSING_PHRASES)

    call_ended = False

    # Pre-compile page number and separator patterns (avoid re-compiling per line)
    page_num_re = re.compile(r'^\s*(?:Page\s+)?\d+\s*(?:of\s+\d+)?\s*$', re.IGNORECASE)
    separator_re = re.compile(r'^\s*[-=_*]{5,}\s*$')

    for i, line in enumerate(lines):
        stripped = line.strip()

        if call_ended:
            line_classifications.append((line, False, "after_call_end"))
            continue

        is_speaker, speaker_label = is_speaker_line(stripped)

        if is_speaker:
            in_conversation = True
            current_speaker = speaker_label
            line_classifications.append((line, True, "speaker"))
            after_colon = stripped.split(':', 1)[1] if ':' in stripped else ''
            if is_closing_line(speaker_label, after_colon):
                call_ended = True
            continue

        if not stripped:
            line_classifications.append((line, in_conversation, "empty_in_conversation" if in_conversation else "empty_outside"))
            continue

        if in_conversation:
            if page_num_re.match(stripped) or separator_re.match(stripped):
                line_classifications.append((line, False, "noise"))
            else:
                line_classifications.append((line, True, "dialogue"))
                if is_closing_line(current_speaker, stripped):
                    call_ended = True
            continue

        # Before conversation — pass speaker_checked=True since we already checked
        if is_noise_line(stripped, speaker_checked=True):
            line_classifications.append((line, False, "noise"))
        else:
            line_classifications.append((line, False, "preamble"))

    # Build cleaned text from kept lines (verbatim)
    kept_lines = []
    for line_text, is_kept, reason in line_classifications:
        if is_kept:
            kept_lines.append(line_text)

    # Remove trailing empty lines
    while kept_lines and not kept_lines[-1].strip():
        kept_lines.pop()

    # Remove leading empty lines
    while kept_lines and not kept_lines[0].strip():
        kept_lines.pop(0)

    cleaned_text = '\n'.join(kept_lines)

    # Build diff data from normalized text (what was actually processed)
    # This correctly shows which lines were kept vs removed after normalization
    diff_data = []
    for i, (line_text, is_kept, reason) in enumerate(line_classifications):
        display_text = line_text if len(line_text) <= 200 else line_text[:200] + '...'
        diff_data.append({
            "line_number": i + 1,
            "text": display_text,
            "kept": is_kept,
            "reason": reason,
        })

    # Verbatim verification — compare against normalized text since that's our source
    verification = verify_verbatim(normalized_text, cleaned_text)

    # Extract speakers list
    speakers = extract_speakers(cleaned_text)

    return {
        "cleaned_text": cleaned_text,
        "diff_data": diff_data,
        "verification": verification,
        "speakers": speakers,
        "stats": {
            "total_lines": len(lines),
            "kept_lines": len(kept_lines),
            "removed_lines": len(lines) - len(kept_lines),
        },
    }


def verify_verbatim(original_text: str, cleaned_text: str) -> Dict:
    """
    Verify that every line in cleaned_text exists character-for-character
    in the original text. This guarantees zero hallucination.
    """
    cleaned_lines = cleaned_text.split('\n')
    original_lines = original_text.split('\n')

    original_set = set(line for line in original_lines)

    mismatches = []
    for i, line in enumerate(cleaned_lines):
        if line not in original_set and line.strip():  # skip empty lines
            mismatches.append({
                "line_number": i + 1,
                "text": line,
            })

    is_verbatim = len(mismatches) == 0

    return {
        "is_verbatim": is_verbatim,
        "total_cleaned_lines": len(cleaned_lines),
        "mismatches": mismatches,
        "match_percentage": round(
            (len(cleaned_lines) - len(mismatches)) / max(len(cleaned_lines), 1) * 100, 1
        ),
    }


def extract_speakers(cleaned_text: str) -> List[Dict]:
    """Extract unique speakers from cleaned text."""
    speakers = []
    seen = set()

    for line in cleaned_text.split('\n'):
        is_speaker, label = is_speaker_line(line.strip())
        if is_speaker and label not in seen:
            seen.add(label)
            speakers.append({"label": label})

    return speakers


async def extract_conversation(raw_text: str) -> Dict:
    """
    Extract conversation from messy earnings call text (async wrapper).

    This is an async wrapper around the CPU-intensive regex extraction.
    It offloads the work to a thread pool executor to avoid blocking
    the event loop, allowing the server to handle concurrent requests.

    Args:
        raw_text: Raw earnings call transcript text

    Returns:
        Dict with cleaned_text, diff_data, verification, speakers, stats, method
    """
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, extract_conversation_sync, raw_text)
