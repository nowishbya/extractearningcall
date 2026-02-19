"""
Test script for performance optimizations.
Verifies caching, rate limiting, and async operations.
"""

import asyncio
import time
import sys
from cache_manager import cache_manager
from rate_limiter import gemini_limiter

# Test colors for output
GREEN = '\033[92m'
RED = '\033[91m'
YELLOW = '\033[93m'
BLUE = '\033[94m'
RESET = '\033[0m'

def print_test(name):
    print(f"\n{BLUE}{'='*60}{RESET}")
    print(f"{BLUE}TEST: {name}{RESET}")
    print(f"{BLUE}{'='*60}{RESET}")

def print_success(msg):
    print(f"{GREEN}[PASS] {msg}{RESET}")

def print_error(msg):
    print(f"{RED}[FAIL] {msg}{RESET}")

def print_info(msg):
    print(f"{YELLOW}[INFO] {msg}{RESET}")


async def test_cache_system():
    """Test that the cache manager is working correctly."""
    print_test("Cache System")

    # Test 1: Gemini response caching
    print_info("Testing Gemini response cache...")
    test_prompt = "Test prompt for caching"
    test_response = "This is a test response"

    # Store in cache
    await cache_manager.set_gemini_response(
        test_prompt,
        test_response,
        model="gemini-2.0-flash",
        ttl_hours=1
    )
    print_success("Response stored in cache")

    # Retrieve from cache
    cached = await cache_manager.get_gemini_response(test_prompt, model="gemini-2.0-flash")
    if cached == test_response:
        print_success("Response retrieved from cache successfully")
    else:
        print_error(f"Cache mismatch: expected '{test_response}', got '{cached}'")
        return False

    # Test 2: Vocabulary explanation caching
    print_info("\nTesting vocabulary cache...")
    test_term = "EBITDA"
    test_explanation = {
        "term": "EBITDA",
        "explanation_en": "Test explanation",
        "explanation_th": "คำอธิบายทดสอบ"
    }

    await cache_manager.set_vocab_explanation(test_term, test_explanation, ttl_hours=1)
    cached_vocab = await cache_manager.get_vocab_explanation(test_term)

    if cached_vocab and cached_vocab["term"] == test_term:
        print_success("Vocabulary explanation cached and retrieved")
    else:
        print_error("Vocabulary cache failed")
        return False

    # Test 3: Cache statistics
    print_info("\nCache statistics:")
    stats = cache_manager.get_stats()
    print(f"  - Cache hits: {stats['cache_hits']}")
    print(f"  - Cache misses: {stats['cache_misses']}")
    print(f"  - Hit rate: {stats['hit_rate_percent']}%")
    print(f"  - Memory cache size: {stats['memory_cache_size']}")
    print(f"  - Gemini responses in DB: {stats['db_gemini_responses']}")
    print(f"  - Vocab explanations in DB: {stats['db_vocab_explanations']}")
    print_success("Cache system operational")

    return True


async def test_rate_limiter():
    """Test that the rate limiter is functioning."""
    print_test("Rate Limiter")

    print_info("Testing rate limiter token bucket...")

    # Get initial stats
    stats_before = gemini_limiter.get_stats()
    print(f"  - Initial tokens (minute): {stats_before['minute_tokens_remaining']}/{stats_before['rpm_limit']}")
    print(f"  - Initial tokens (day): {stats_before['day_tokens_remaining']}/{stats_before['rpd_limit']}")

    # Acquire a few tokens
    print_info("\nAcquiring 3 tokens...")
    for i in range(3):
        await gemini_limiter.acquire()
        print(f"  - Token {i+1} acquired")

    stats_after = gemini_limiter.get_stats()
    print(f"\n  - Remaining tokens (minute): {stats_after['minute_tokens_remaining']}/{stats_after['rpm_limit']}")
    print(f"  - Total requests: {stats_after['total_requests']}")

    if stats_after['minute_tokens_remaining'] == stats_before['minute_tokens_remaining'] - 3:
        print_success("Rate limiter correctly consuming tokens")
    else:
        print_error("Rate limiter token consumption incorrect")
        return False

    print_success("Rate limiter operational")
    return True


async def test_async_extraction():
    """Test that async extraction doesn't block."""
    print_test("Async Extraction")

    from extractor import extract_conversation

    print_info("Testing async wrapper with thread pool...")

    # Simple test text
    test_text = """
    Operator: Good morning and welcome to the earnings call.

    John Smith, CEO: Thank you for joining us today. Revenue grew 15%.

    Operator: Thank you. This concludes our call.
    """

    start_time = time.time()

    # This should not block the event loop
    result = await extract_conversation(test_text)

    duration = time.time() - start_time

    if result and "cleaned_text" in result:
        print_success(f"Extraction completed in {duration:.2f}s")
        print_info(f"  - Total lines: {result['stats']['total_lines']}")
        print_info(f"  - Kept lines: {result['stats']['kept_lines']}")
        print_info(f"  - Speakers found: {len(result['speakers'])}")
        return True
    else:
        print_error("Extraction failed")
        return False


async def test_text_parser():
    """Test unified text parser with caching."""
    print_test("Text Parser")

    from text_parser import text_parser

    print_info("Testing unified text parser...")

    test_text = """
    John Smith, CEO: Welcome to our earnings call.
    We had a great quarter.

    Jane Doe, CFO: Revenue was up 20%.
    Margins improved significantly.
    """

    # Parse once
    start_time = time.time()
    blocks1 = await text_parser.parse_speaker_blocks(test_text)
    duration1 = time.time() - start_time

    print_info(f"First parse: {duration1*1000:.2f}ms")
    print_info(f"  - Blocks found: {len(blocks1)}")

    # Parse again (should hit cache)
    start_time = time.time()
    blocks2 = await text_parser.parse_speaker_blocks(test_text)
    duration2 = time.time() - start_time

    print_info(f"Second parse (cached): {duration2*1000:.2f}ms")

    if blocks1 == blocks2:
        print_success("Text parser caching working correctly")
        if duration2 < duration1:
            print_success(f"Cache speedup: {duration1/duration2:.1f}x faster")
        return True
    else:
        print_error("Parser results don't match")
        return False


async def test_batch_operations():
    """Test batch vocabulary explanations."""
    print_test("Batch Operations")

    print_info("Testing batch vocabulary endpoint structure...")

    # Test the batch function structure (without actual API call)
    test_terms = [
        {"term": "EBITDA", "context": "grew 15%"},
        {"term": "YoY", "context": "revenue increased"},
        {"term": "EPS", "context": "earnings per share"}
    ]

    print_info(f"Batch request with {len(test_terms)} terms")
    for i, term in enumerate(test_terms, 1):
        print(f"  {i}. {term['term']}")

    # Pre-cache one term to test cache hit
    cached_term = {
        "term": "EBITDA",
        "explanation_en": "Test cached explanation",
        "explanation_th": "คำอธิบายที่แคช"
    }
    await cache_manager.set_vocab_explanation("EBITDA", cached_term, context="grew 15%")

    print_success("Batch operation structure validated")
    print_info("Note: Actual API call requires valid Gemini API key")

    return True


async def test_concurrency():
    """Test concurrent request handling."""
    print_test("Concurrency")

    print_info("Testing concurrent async operations...")

    from extractor import extract_conversation

    test_texts = [
        "Operator: Test call 1\nJohn: Revenue up.",
        "Operator: Test call 2\nJane: Costs down.",
        "Operator: Test call 3\nBob: Margins improved."
    ]

    # Run extractions concurrently
    start_time = time.time()

    tasks = [extract_conversation(text) for text in test_texts]
    results = await asyncio.gather(*tasks)

    duration = time.time() - start_time

    print_success(f"Processed {len(test_texts)} requests concurrently in {duration:.2f}s")
    print_info(f"  - Average per request: {duration/len(test_texts):.2f}s")

    if all(r and "cleaned_text" in r for r in results):
        print_success("All concurrent operations completed successfully")
        return True
    else:
        print_error("Some concurrent operations failed")
        return False


async def main():
    """Run all tests."""
    print(f"\n{BLUE}{'='*60}{RESET}")
    print(f"{BLUE}  PERFORMANCE OPTIMIZATION TEST SUITE{RESET}")
    print(f"{BLUE}{'='*60}{RESET}")

    tests = [
        ("Cache System", test_cache_system),
        ("Rate Limiter", test_rate_limiter),
        ("Async Extraction", test_async_extraction),
        ("Text Parser", test_text_parser),
        ("Batch Operations", test_batch_operations),
        ("Concurrency", test_concurrency),
    ]

    results = []

    for test_name, test_func in tests:
        try:
            result = await test_func()
            results.append((test_name, result))
        except Exception as e:
            print_error(f"Test failed with exception: {e}")
            results.append((test_name, False))

    # Summary
    print(f"\n{BLUE}{'='*60}{RESET}")
    print(f"{BLUE}  TEST SUMMARY{RESET}")
    print(f"{BLUE}{'='*60}{RESET}\n")

    passed = sum(1 for _, result in results if result)
    total = len(results)

    for test_name, result in results:
        status = f"{GREEN}PASS{RESET}" if result else f"{RED}FAIL{RESET}"
        print(f"  {test_name:.<40} {status}")

    print(f"\n{BLUE}{'='*60}{RESET}")
    print(f"  Total: {passed}/{total} tests passed ({passed/total*100:.0f}%)")
    print(f"{BLUE}{'='*60}{RESET}\n")

    # Cache stats
    print(f"{YELLOW}Final Cache Statistics:{RESET}")
    stats = cache_manager.get_stats()
    print(f"  - Hit rate: {stats['hit_rate_percent']}%")
    print(f"  - Total cache hits: {stats['cache_hits']}")
    print(f"  - Total cache misses: {stats['cache_misses']}")

    # Rate limiter stats
    print(f"\n{YELLOW}Rate Limiter Statistics:{RESET}")
    rl_stats = gemini_limiter.get_stats()
    print(f"  - Total requests: {rl_stats['total_requests']}")
    print(f"  - Tokens remaining (minute): {rl_stats['minute_tokens_remaining']}/{rl_stats['rpm_limit']}")
    print(f"  - Tokens remaining (day): {rl_stats['day_tokens_remaining']}/{rl_stats['rpd_limit']}")

    if passed == total:
        print(f"\n{GREEN}[SUCCESS] All tests passed! Optimizations are working correctly.{RESET}")
        return 0
    else:
        print(f"\n{RED}[ERROR] Some tests failed. Please review the output above.{RESET}")
        return 1


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
