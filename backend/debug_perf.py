
import time
import json
import sys
import os

# Adjust path to import extractor
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from extractor import extract_conversation

def run_benchmark():
    file_path = "debug_sample.txt"
    if not os.path.exists(file_path):
        print(f"Error: {file_path} not found.")
        return

    print(f"Reading {file_path}...")
    with open(file_path, "r", encoding="utf-8") as f:
        transcript_text = f.read()

    print(f"Transcript length: {len(transcript_text)} chars")
    print(f"Line count: {len(transcript_text.splitlines())}")
    
    print("Starting extraction...")
    start_time = time.time()
    
    # Run extraction
    result = extract_conversation(transcript_text)
    
    end_time = time.time()
    duration = end_time - start_time
    
    print(f"\nExtraction took: {duration:.4f} seconds")
    print(f"Kept lines: {result['stats']['kept_lines']}")
    print(f"Diff data size: {len(result['diff_data'])}")
    
    # Check payload size
    payload = json.dumps(result)
    print(f"JSON Payload size: {len(payload) / 1024 / 1024:.2f} MB")
    
    if len(result['cleaned_text']) > 0:
        print("\n--- First 500 chars of cleaned text ---")
        print(result['cleaned_text'][:500])
        print("---------------------------------------")

if __name__ == "__main__":
    run_benchmark()
