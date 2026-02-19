"""
Rate Limiter for Gemini API Calls
Implements token bucket algorithm with exponential backoff and retry logic.
"""

import asyncio
import time
from typing import Callable, Any
from functools import wraps
import logging

logger = logging.getLogger(__name__)

class RateLimiter:
    """
    Token bucket rate limiter for Gemini API calls.

    Gemini Flash API Limits:
    - 15 requests per minute (RPM)
    - 1500 requests per day (RPD)
    - 1 million tokens per minute (TPM) - not enforced here

    The token bucket algorithm allows bursts while maintaining average rate.
    """

    def __init__(
        self,
        requests_per_minute: int = 15,
        requests_per_day: int = 1500
    ):
        """
        Initialize rate limiter.

        Args:
            requests_per_minute: Maximum requests per minute
            requests_per_day: Maximum requests per day
        """
        self.rpm = requests_per_minute
        self.rpd = requests_per_day

        # Token buckets
        self.minute_tokens = requests_per_minute
        self.day_tokens = requests_per_day

        # Bucket reset times
        self.last_minute_reset = time.time()
        self.last_day_reset = time.time()

        # Lock for thread safety
        self.lock = asyncio.Lock()

        # Statistics
        self.total_requests = 0
        self.total_waits = 0
        self.total_wait_time = 0.0

    async def acquire(self):
        """
        Acquire permission to make an API call.
        Blocks if rate limit is exceeded until tokens are available.
        """
        async with self.lock:
            now = time.time()

            # Reset minute bucket if 60 seconds have passed
            if now - self.last_minute_reset >= 60:
                self.minute_tokens = self.rpm
                self.last_minute_reset = now
                logger.debug(f"Rate limiter: minute bucket reset to {self.rpm} tokens")

            # Reset day bucket if 24 hours have passed
            if now - self.last_day_reset >= 86400:
                self.day_tokens = self.rpd
                self.last_day_reset = now
                logger.debug(f"Rate limiter: day bucket reset to {self.rpd} tokens")

            # Wait if no minute tokens available
            if self.minute_tokens <= 0:
                wait_time = 60 - (now - self.last_minute_reset)
                if wait_time > 0:
                    logger.warning(
                        f"Rate limit (RPM): waiting {wait_time:.1f}s "
                        f"for minute bucket to reset"
                    )
                    self.total_waits += 1
                    self.total_wait_time += wait_time
                    await asyncio.sleep(wait_time)

                    # Reset after waiting
                    self.minute_tokens = self.rpm
                    self.last_minute_reset = time.time()

            # Check day tokens
            if self.day_tokens <= 0:
                wait_time = 86400 - (time.time() - self.last_day_reset)
                hours_remaining = wait_time / 3600
                raise Exception(
                    f"Daily rate limit exceeded ({self.rpd} requests/day). "
                    f"Resets in {hours_remaining:.1f} hours"
                )

            # Consume tokens
            self.minute_tokens -= 1
            self.day_tokens -= 1
            self.total_requests += 1

            logger.debug(
                f"Rate limiter: tokens remaining - "
                f"minute: {self.minute_tokens}/{self.rpm}, "
                f"day: {self.day_tokens}/{self.rpd}"
            )

    def get_stats(self) -> dict:
        """Get rate limiter statistics."""
        return {
            "total_requests": self.total_requests,
            "total_waits": self.total_waits,
            "total_wait_time_seconds": round(self.total_wait_time, 2),
            "minute_tokens_remaining": self.minute_tokens,
            "day_tokens_remaining": self.day_tokens,
            "rpm_limit": self.rpm,
            "rpd_limit": self.rpd,
        }


# Global rate limiter instance for Gemini API
gemini_limiter = RateLimiter(requests_per_minute=15, requests_per_day=1500)


def with_retry_and_rate_limit(max_retries: int = 3, backoff_factor: float = 2.0):
    """
    Decorator for Gemini API calls with automatic retry and rate limiting.

    Features:
    - Acquires rate limit token before each call
    - Retries on transient errors (429, 500, 503)
    - Exponential backoff between retries
    - Logs errors and retries

    Usage:
        @with_retry_and_rate_limit(max_retries=3)
        async def call_gemini_api(prompt):
            response = await model.generate_content_async(prompt)
            return response.text

    Args:
        max_retries: Maximum number of retry attempts
        backoff_factor: Multiplier for exponential backoff (seconds)

    Returns:
        Decorated async function with retry logic
    """
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        async def wrapper(*args, **kwargs) -> Any:
            last_error = None

            for attempt in range(max_retries):
                try:
                    # Acquire rate limit token
                    await gemini_limiter.acquire()

                    # Call the actual API function
                    result = await func(*args, **kwargs)
                    return result

                except Exception as e:
                    last_error = e
                    error_str = str(e).lower()

                    # Log the error
                    logger.warning(
                        f"API call failed (attempt {attempt + 1}/{max_retries}): "
                        f"{str(e)[:200]}"
                    )

                    # Check if error is retryable
                    retryable_codes = ["429", "500", "503", "timeout", "connection"]
                    is_retryable = any(code in error_str for code in retryable_codes)

                    if is_retryable and attempt < max_retries - 1:
                        # Calculate backoff time with exponential increase
                        wait_time = backoff_factor ** attempt
                        logger.info(f"Retrying in {wait_time:.1f}s...")
                        await asyncio.sleep(wait_time)
                        continue

                    # Non-retryable error or max retries reached
                    logger.error(
                        f"API call failed after {attempt + 1} attempts: {str(e)[:200]}"
                    )
                    raise

            # All retries exhausted
            raise last_error

        return wrapper
    return decorator


def with_rate_limit_only():
    """
    Decorator for rate limiting without retry logic.

    Use this for operations where retry doesn't make sense,
    but rate limiting is still needed.

    Usage:
        @with_rate_limit_only()
        async def call_api():
            # ... API call
    """
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        async def wrapper(*args, **kwargs) -> Any:
            await gemini_limiter.acquire()
            return await func(*args, **kwargs)
        return wrapper
    return decorator


# Synchronous version for non-async code (if needed)
class SyncRateLimiter:
    """
    Synchronous version of rate limiter for non-async code.

    Note: Prefer async version for better performance.
    """

    def __init__(self, requests_per_minute: int = 15, requests_per_day: int = 1500):
        self.rpm = requests_per_minute
        self.rpd = requests_per_day
        self.minute_tokens = requests_per_minute
        self.day_tokens = requests_per_day
        self.last_minute_reset = time.time()
        self.last_day_reset = time.time()

    def acquire(self):
        """Acquire permission to make an API call (blocking)."""
        now = time.time()

        # Reset minute bucket
        if now - self.last_minute_reset >= 60:
            self.minute_tokens = self.rpm
            self.last_minute_reset = now

        # Reset day bucket
        if now - self.last_day_reset >= 86400:
            self.day_tokens = self.rpd
            self.last_day_reset = now

        # Wait if no minute tokens
        if self.minute_tokens <= 0:
            wait_time = 60 - (now - self.last_minute_reset)
            if wait_time > 0:
                logger.warning(f"Rate limit: waiting {wait_time:.1f}s")
                time.sleep(wait_time)
                self.minute_tokens = self.rpm
                self.last_minute_reset = time.time()

        # Check day tokens
        if self.day_tokens <= 0:
            raise Exception("Daily rate limit exceeded")

        # Consume tokens
        self.minute_tokens -= 1
        self.day_tokens -= 1
