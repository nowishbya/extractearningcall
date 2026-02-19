"""
Cache Manager for Earnings Call Processor
Provides multi-layer caching with SQLite persistence and in-memory LRU.
"""

import sqlite3
import hashlib
import json
import time
import os
from typing import Optional, Dict, Any, List
from functools import lru_cache
import asyncio
from contextlib import asynccontextmanager

class CacheManager:
    """
    Multi-layer cache system with SQLite persistence and in-memory LRU.

    Cache layers:
    1. In-memory LRU cache (hot data, fast access)
    2. SQLite database (persistent storage)

    Cached data types:
    - Gemini API responses (extraction, translation, vocab, etc.)
    - Parsed speaker blocks
    - Translation results
    """

    def __init__(self, db_path: str = "cache.db", max_memory_items: int = 100):
        """
        Initialize cache manager.

        Args:
            db_path: Path to SQLite database file
            max_memory_items: Maximum items in in-memory cache
        """
        self.db_path = os.path.join(os.path.dirname(__file__), db_path)
        self.max_memory_items = max_memory_items
        self._memory_cache: Dict[str, Any] = {}
        self._cache_hits = 0
        self._cache_misses = 0
        self._lock = asyncio.Lock()

        self._init_db()

    def _init_db(self):
        """Initialize SQLite database with required tables."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        # Gemini API responses table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS gemini_responses (
                cache_key TEXT PRIMARY KEY,
                prompt_hash TEXT NOT NULL,
                response_text TEXT NOT NULL,
                response_metadata TEXT,
                created_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL,
                hit_count INTEGER DEFAULT 0,
                last_accessed INTEGER
            )
        """)

        # Parsed blocks table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS parsed_blocks (
                cache_key TEXT PRIMARY KEY,
                text_hash TEXT NOT NULL,
                blocks_json TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL
            )
        """)

        # Translations table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS translations (
                cache_key TEXT PRIMARY KEY,
                source_hash TEXT NOT NULL,
                source_lang TEXT NOT NULL,
                target_lang TEXT NOT NULL,
                translation_json TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL
            )
        """)

        # Vocabulary explanations table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS vocab_explanations (
                cache_key TEXT PRIMARY KEY,
                term TEXT NOT NULL,
                context_hash TEXT,
                explanation_json TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL
            )
        """)

        # Create indices for faster lookups
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_prompt_hash ON gemini_responses(prompt_hash)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_text_hash ON parsed_blocks(text_hash)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_source_hash ON translations(source_hash)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_term ON vocab_explanations(term)")

        conn.commit()
        conn.close()

    @staticmethod
    def _compute_hash(data: str) -> str:
        """Compute SHA256 hash of data."""
        return hashlib.sha256(data.encode('utf-8')).hexdigest()

    @staticmethod
    def _compute_cache_key(*parts: str) -> str:
        """Compute cache key from multiple parts."""
        combined = "|".join(str(p) for p in parts)
        return hashlib.sha256(combined.encode('utf-8')).hexdigest()

    async def _cleanup_expired(self):
        """Remove expired entries from database."""
        async with self._lock:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()

            current_time = int(time.time())

            cursor.execute("DELETE FROM gemini_responses WHERE expires_at < ?", (current_time,))
            cursor.execute("DELETE FROM parsed_blocks WHERE expires_at < ?", (current_time,))
            cursor.execute("DELETE FROM translations WHERE expires_at < ?", (current_time,))
            cursor.execute("DELETE FROM vocab_explanations WHERE expires_at < ?", (current_time,))

            deleted = cursor.rowcount
            conn.commit()
            conn.close()

            if deleted > 0:
                print(f"Cache cleanup: removed {deleted} expired entries")

    # ===== Gemini API Response Caching =====

    async def get_gemini_response(self, prompt: str, model: str = "gemini-2.0-flash") -> Optional[str]:
        """
        Get cached Gemini API response.

        Args:
            prompt: The prompt sent to Gemini
            model: Model identifier

        Returns:
            Cached response text or None if not found
        """
        cache_key = self._compute_cache_key("gemini", model, prompt)

        # Check memory cache first
        if cache_key in self._memory_cache:
            self._cache_hits += 1
            return self._memory_cache[cache_key]

        # Check SQLite
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        current_time = int(time.time())
        cursor.execute("""
            SELECT response_text, expires_at
            FROM gemini_responses
            WHERE cache_key = ? AND expires_at > ?
        """, (cache_key, current_time))

        row = cursor.fetchone()

        if row:
            response_text, expires_at = row

            # Update hit count and last accessed
            cursor.execute("""
                UPDATE gemini_responses
                SET hit_count = hit_count + 1, last_accessed = ?
                WHERE cache_key = ?
            """, (current_time, cache_key))
            conn.commit()

            # Add to memory cache
            self._memory_cache[cache_key] = response_text
            self._cache_hits += 1

            conn.close()
            return response_text

        conn.close()
        self._cache_misses += 1
        return None

    async def set_gemini_response(
        self,
        prompt: str,
        response: str,
        model: str = "gemini-2.0-flash",
        ttl_hours: int = 168  # 7 days default
    ):
        """
        Cache Gemini API response.

        Args:
            prompt: The prompt sent to Gemini
            response: Response from Gemini
            model: Model identifier
            ttl_hours: Time to live in hours
        """
        cache_key = self._compute_cache_key("gemini", model, prompt)
        prompt_hash = self._compute_hash(prompt)

        current_time = int(time.time())
        expires_at = current_time + (ttl_hours * 3600)

        # Store in SQLite
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute("""
            INSERT OR REPLACE INTO gemini_responses
            (cache_key, prompt_hash, response_text, created_at, expires_at, last_accessed, hit_count)
            VALUES (?, ?, ?, ?, ?, ?, 0)
        """, (cache_key, prompt_hash, response, current_time, expires_at, current_time))

        conn.commit()
        conn.close()

        # Store in memory cache
        self._memory_cache[cache_key] = response

        # Limit memory cache size
        if len(self._memory_cache) > self.max_memory_items:
            # Remove oldest item (simple FIFO, could use LRU)
            oldest_key = next(iter(self._memory_cache))
            del self._memory_cache[oldest_key]

    # ===== Parsed Blocks Caching =====

    async def get_parsed_blocks(self, text_hash: str) -> Optional[List[Dict]]:
        """
        Get cached parsed speaker blocks.

        Args:
            text_hash: Hash of the cleaned text

        Returns:
            List of parsed blocks or None if not found
        """
        cache_key = self._compute_cache_key("blocks", text_hash)

        # Check memory cache
        if cache_key in self._memory_cache:
            self._cache_hits += 1
            return self._memory_cache[cache_key]

        # Check SQLite
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        current_time = int(time.time())
        cursor.execute("""
            SELECT blocks_json
            FROM parsed_blocks
            WHERE cache_key = ? AND expires_at > ?
        """, (cache_key, current_time))

        row = cursor.fetchone()
        conn.close()

        if row:
            blocks = json.loads(row[0])
            self._memory_cache[cache_key] = blocks
            self._cache_hits += 1
            return blocks

        self._cache_misses += 1
        return None

    async def set_parsed_blocks(
        self,
        text_hash: str,
        blocks: List[Dict],
        ttl_hours: int = 24
    ):
        """
        Cache parsed speaker blocks.

        Args:
            text_hash: Hash of the cleaned text
            blocks: List of parsed speaker blocks
            ttl_hours: Time to live in hours (default 24)
        """
        cache_key = self._compute_cache_key("blocks", text_hash)

        current_time = int(time.time())
        expires_at = current_time + (ttl_hours * 3600)

        blocks_json = json.dumps(blocks, ensure_ascii=False)

        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute("""
            INSERT OR REPLACE INTO parsed_blocks
            (cache_key, text_hash, blocks_json, created_at, expires_at)
            VALUES (?, ?, ?, ?, ?)
        """, (cache_key, text_hash, blocks_json, current_time, expires_at))

        conn.commit()
        conn.close()

        self._memory_cache[cache_key] = blocks

    # ===== Translation Caching =====

    async def get_translation(
        self,
        source_text: str,
        source_lang: str = "en",
        target_lang: str = "th"
    ) -> Optional[Dict]:
        """
        Get cached translation.

        Args:
            source_text: Text to translate
            source_lang: Source language code
            target_lang: Target language code

        Returns:
            Translation result or None if not found
        """
        source_hash = self._compute_hash(source_text)
        cache_key = self._compute_cache_key("translation", source_hash, source_lang, target_lang)

        # Check memory cache
        if cache_key in self._memory_cache:
            self._cache_hits += 1
            return self._memory_cache[cache_key]

        # Check SQLite
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        current_time = int(time.time())
        cursor.execute("""
            SELECT translation_json
            FROM translations
            WHERE cache_key = ? AND expires_at > ?
        """, (cache_key, current_time))

        row = cursor.fetchone()
        conn.close()

        if row:
            translation = json.loads(row[0])
            self._memory_cache[cache_key] = translation
            self._cache_hits += 1
            return translation

        self._cache_misses += 1
        return None

    async def set_translation(
        self,
        source_text: str,
        translation_result: Dict,
        source_lang: str = "en",
        target_lang: str = "th",
        ttl_hours: int = 720  # 30 days default
    ):
        """
        Cache translation result.

        Args:
            source_text: Original text
            translation_result: Translation data
            source_lang: Source language code
            target_lang: Target language code
            ttl_hours: Time to live in hours
        """
        source_hash = self._compute_hash(source_text)
        cache_key = self._compute_cache_key("translation", source_hash, source_lang, target_lang)

        current_time = int(time.time())
        expires_at = current_time + (ttl_hours * 3600)

        translation_json = json.dumps(translation_result, ensure_ascii=False)

        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute("""
            INSERT OR REPLACE INTO translations
            (cache_key, source_hash, source_lang, target_lang, translation_json, created_at, expires_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (cache_key, source_hash, source_lang, target_lang, translation_json, current_time, expires_at))

        conn.commit()
        conn.close()

        self._memory_cache[cache_key] = translation_result

    # ===== Vocabulary Explanation Caching =====

    async def get_vocab_explanation(self, term: str, context: str = "") -> Optional[Dict]:
        """
        Get cached vocabulary explanation.

        Args:
            term: Financial/technical term
            context: Optional context for the term

        Returns:
            Explanation dict or None if not found
        """
        context_hash = self._compute_hash(context) if context else ""
        cache_key = self._compute_cache_key("vocab", term.lower(), context_hash)

        # Check memory cache
        if cache_key in self._memory_cache:
            self._cache_hits += 1
            return self._memory_cache[cache_key]

        # Check SQLite
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        current_time = int(time.time())
        cursor.execute("""
            SELECT explanation_json
            FROM vocab_explanations
            WHERE cache_key = ? AND expires_at > ?
        """, (cache_key, current_time))

        row = cursor.fetchone()
        conn.close()

        if row:
            explanation = json.loads(row[0])
            self._memory_cache[cache_key] = explanation
            self._cache_hits += 1
            return explanation

        self._cache_misses += 1
        return None

    async def set_vocab_explanation(
        self,
        term: str,
        explanation: Dict,
        context: str = "",
        ttl_hours: int = 2160  # 90 days default
    ):
        """
        Cache vocabulary explanation.

        Args:
            term: Financial/technical term
            explanation: Explanation data (en, th)
            context: Optional context
            ttl_hours: Time to live in hours
        """
        context_hash = self._compute_hash(context) if context else ""
        cache_key = self._compute_cache_key("vocab", term.lower(), context_hash)

        current_time = int(time.time())
        expires_at = current_time + (ttl_hours * 3600)

        explanation_json = json.dumps(explanation, ensure_ascii=False)

        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute("""
            INSERT OR REPLACE INTO vocab_explanations
            (cache_key, term, context_hash, explanation_json, created_at, expires_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (cache_key, term, context_hash, explanation_json, current_time, expires_at))

        conn.commit()
        conn.close()

        self._memory_cache[cache_key] = explanation

    # ===== Pre-populate Common Terms =====

    async def prepopulate_common_terms(self, common_terms: Dict[str, Dict]):
        """
        Pre-populate cache with common financial terms.

        Args:
            common_terms: Dict of {term: {explanation_en, explanation_th}}
        """
        for term, explanation in common_terms.items():
            await self.set_vocab_explanation(term, explanation, ttl_hours=8760)  # 1 year

        print(f"Pre-populated {len(common_terms)} common financial terms")

    # ===== Statistics =====

    def get_stats(self) -> Dict[str, Any]:
        """Get cache statistics."""
        total_requests = self._cache_hits + self._cache_misses
        hit_rate = (self._cache_hits / total_requests * 100) if total_requests > 0 else 0

        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute("SELECT COUNT(*) FROM gemini_responses")
        gemini_count = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM parsed_blocks")
        blocks_count = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM translations")
        translations_count = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM vocab_explanations")
        vocab_count = cursor.fetchone()[0]

        conn.close()

        return {
            "cache_hits": self._cache_hits,
            "cache_misses": self._cache_misses,
            "hit_rate_percent": round(hit_rate, 2),
            "memory_cache_size": len(self._memory_cache),
            "db_gemini_responses": gemini_count,
            "db_parsed_blocks": blocks_count,
            "db_translations": translations_count,
            "db_vocab_explanations": vocab_count,
        }


# Global cache manager instance
cache_manager = CacheManager()
