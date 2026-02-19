"""
Unified Text Parser for Earnings Call Transcripts
Consolidates parsing logic from translator.py and pdf_generator.py with caching.
"""

import re
import hashlib
from typing import List, Dict, Tuple, Optional
from cache_manager import cache_manager

# Consolidated speaker patterns (from translator.py and pdf_generator.py)
SPEAKER_PATTERN_DASH = re.compile(
    r'^([A-Z][a-zA-Z\.\-\' ]+\s*(?:--|-|\u2013|\u2014)\s*[A-Za-z\.\-\/\' &,]+(?:\s*(?:--|-|\u2013|\u2014)\s*[A-Za-z\.\-\/\' &,]+)*)\s*:\s*(.*)',
)

SPEAKER_PATTERN = re.compile(
    r'^([A-Z][a-zA-Z\.\-\' ]+(?:,\s*[A-Za-z\.\-\/\' &]+)*)\s*:\s*(.*)',
)

SIMPLE_SPEAKER = re.compile(
    r'^((?:Conference\s+)?Operator|Moderator)\s*:\s*(.*)',
    re.IGNORECASE,
)

# Words that appear in sentences but never in speaker names (from pdf_generator.py)
_NON_SPEAKER_WORDS = {
    'they', 'them', 'their', 'these', 'those', 'this', 'that',
    'we', 'our', 'us', 'you', 'your',
    'the', 'a', 'an', 'is', 'are', 'was', 'were', 'be', 'been',
    'has', 'have', 'had', 'do', 'does', 'did',
    'can', 'could', 'will', 'would', 'shall', 'should', 'may', 'might', 'must',
    'not', 'no', 'but', 'or', 'and', 'if', 'for', 'with', 'from', 'to', 'in',
    'on', 'at', 'by', 'about', 'into', 'over', 'after', 'before',
    'also', 'just', 'so', 'very', 'really', 'now', 'here', 'there',
    'it', 'its', 'what', 'which', 'who', 'how', 'when', 'where', 'why',
    'all', 'each', 'every', 'both', 'few', 'more', 'most', 'other', 'some',
    'going', 'think', 'know', 'want', 'need', 'make', 'take', 'see', 'get',
    'run', 'look', 'come', 'go', 'say', 'said',
}


class TextParser:
    """
    Centralized text parsing with caching for earnings call transcripts.

    Consolidates parsing logic from translator.py and pdf_generator.py
    to avoid redundant parsing of the same text.
    """

    def __init__(self, cache_manager_instance=None):
        """
        Initialize text parser.

        Args:
            cache_manager_instance: Optional cache manager (defaults to global instance)
        """
        self.cache_manager = cache_manager_instance or cache_manager

    @staticmethod
    def _compute_hash(text: str) -> str:
        """Compute SHA256 hash of text for cache key."""
        return hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]

    @staticmethod
    def _is_plausible_speaker(label: str) -> bool:
        """
        Check if a matched label is plausibly a speaker name, not a sentence fragment.

        From pdf_generator.py - prevents false positives like:
        "This was a great quarter:" being parsed as speaker "This was a great quarter"
        """
        label = label.strip()

        # Too long to be a name
        if len(label) > 60:
            return False

        words = label.split()

        # Too many words for a name (even with title: "Andy Jassy, CEO, Amazon" = 4)
        if len(words) > 6:
            return False

        # Check if any word is a common English word (case-insensitive)
        for word in words:
            # Strip commas/periods for comparison
            clean = word.strip('.,;:').lower()
            if clean in _NON_SPEAKER_WORDS:
                return False

        return True

    @staticmethod
    def _split_speaker_label(full_label: str) -> Tuple[str, str]:
        """
        Split 'Andy Jassy, CEO, Amazon' into ('Andy Jassy', 'CEO, Amazon').

        Args:
            full_label: Full speaker label with name and optional role

        Returns:
            Tuple of (name, role)
        """
        parts = full_label.split(',', 1)
        name = parts[0].strip()
        role = parts[1].strip() if len(parts) > 1 else ""
        return name, role

    def _parse_blocks_impl(self, cleaned_text: str) -> List[Dict]:
        """
        Internal implementation of block parsing.

        Parses cleaned transcript into speaker blocks with validation.

        Args:
            cleaned_text: Cleaned earnings call transcript

        Returns:
            List of dicts: [{"speaker": "...", "role": "...", "text": "..."}, ...]
        """
        blocks = []
        current_speaker = ""
        current_role = ""
        current_lines = []

        for line in cleaned_text.split('\n'):
            stripped = line.strip()
            speaker_match = None

            # Try patterns in order (most specific first)
            for pattern in [SPEAKER_PATTERN_DASH, SPEAKER_PATTERN, SIMPLE_SPEAKER]:
                speaker_match = pattern.match(stripped)
                if speaker_match:
                    # Validate that the matched label is actually a speaker name
                    candidate = speaker_match.group(1).strip()
                    if self._is_plausible_speaker(candidate):
                        break
                    else:
                        speaker_match = None  # Reject — it's a sentence, not a name

            if speaker_match:
                # Save previous block
                if current_speaker:
                    blocks.append({
                        "speaker": current_speaker,
                        "role": current_role,
                        "text": '\n'.join(current_lines).strip(),
                    })

                # Parse new speaker
                full_label = speaker_match.group(1).strip()
                current_speaker, current_role = self._split_speaker_label(full_label)
                rest = speaker_match.group(2).strip()
                current_lines = [rest] if rest else []
            else:
                current_lines.append(line)

        # Save last block
        if current_speaker:
            blocks.append({
                "speaker": current_speaker,
                "role": current_role,
                "text": '\n'.join(current_lines).strip(),
            })

        return blocks

    async def parse_speaker_blocks(self, cleaned_text: str, use_cache: bool = True) -> List[Dict]:
        """
        Parse cleaned transcript into speaker blocks with caching.

        Args:
            cleaned_text: Cleaned earnings call transcript
            use_cache: Whether to use cache (default True)

        Returns:
            List of speaker blocks: [{"speaker": "...", "role": "...", "text": "..."}, ...]
        """
        text_hash = self._compute_hash(cleaned_text)

        # Check cache first
        if use_cache:
            cached = await self.cache_manager.get_parsed_blocks(text_hash)
            if cached:
                return cached

        # Parse text
        blocks = self._parse_blocks_impl(cleaned_text)

        # Cache result
        if use_cache:
            await self.cache_manager.set_parsed_blocks(text_hash, blocks)

        return blocks

    async def parse_blocks_for_translator(self, cleaned_text: str) -> List[Dict]:
        """
        Parse blocks in format expected by translator.py.

        Returns:
            [{"speaker": "Andy Jassy, CEO, Amazon", "english": "..."}, ...]
        """
        blocks = await self.parse_speaker_blocks(cleaned_text)

        # Convert to translator format
        result = []
        for block in blocks:
            # Reconstruct full speaker label
            if block["role"]:
                speaker_label = f"{block['speaker']}, {block['role']}"
            else:
                speaker_label = block["speaker"]

            result.append({
                "speaker": speaker_label,
                "english": block["text"],
            })

        return result

    async def parse_blocks_for_pdf(self, cleaned_text: str) -> List[Tuple[str, str]]:
        """
        Parse blocks in format expected by pdf_generator.py.

        Returns:
            [("Andy Jassy, CEO, Amazon", "dialogue text"), ...]
        """
        blocks = await self.parse_speaker_blocks(cleaned_text)

        # Convert to PDF format (tuples)
        result = []
        for block in blocks:
            # Reconstruct full speaker label
            if block["role"]:
                speaker_label = f"{block['speaker']}, {block['role']}"
            else:
                speaker_label = block["speaker"]

            result.append((speaker_label, block["text"]))

        return result

    def parse_blocks_sync(self, cleaned_text: str) -> List[Dict]:
        """
        Synchronous version of parse_speaker_blocks (no caching).

        Use this only if you need synchronous parsing without cache.
        Prefer async version for better performance.

        Returns:
            List of speaker blocks: [{"speaker": "...", "role": "...", "text": "..."}, ...]
        """
        return self._parse_blocks_impl(cleaned_text)


# Global parser instance
text_parser = TextParser()


# Convenience functions for backward compatibility
async def parse_blocks(cleaned_text: str) -> List[Dict]:
    """
    Parse blocks in translator format (backward compatible).

    Args:
        cleaned_text: Cleaned transcript

    Returns:
        [{"speaker": "...", "english": "..."}, ...]
    """
    return await text_parser.parse_blocks_for_translator(cleaned_text)


async def parse_into_blocks(cleaned_text: str) -> List[Tuple[str, str]]:
    """
    Parse blocks in PDF format (backward compatible).

    Args:
        cleaned_text: Cleaned transcript

    Returns:
        [("speaker_label", "dialogue"), ...]
    """
    return await text_parser.parse_blocks_for_pdf(cleaned_text)
