import json
import os
import google.generativeai as genai
import edge_tts
from typing import List, Dict
import asyncio
from dotenv import load_dotenv

load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)

# Prompts
PODCAST_PROMPT = """
You are a scriptwriter for a deeply engaging financial podcast in Thai. 
Your task is to summarize the following earnings call transcript into a lively, conversational, and insightful dialogue between two hosts:
- **Prem** (Female): Enthusiastic, asks questions, clarifies layman terms.
- **Niwat** (Male): Analytical, explains the numbers and strategy.

**Rules:**
1. **Language**: Thai (Natural, spoken style).
2. **Format**: return a JSON array of objects. Each object must have:
   - "speaker": "Prem" or "Niwat"
   - "text": The Thai dialogue line.
3. **Content**: Cover the key highlights (Revenue, Profit, Guidance, Strategy, Key Challenges).
4. **Style**: "NotebookLM" style — deep dive, banter, not robotic reading. Use "Kub/Ka" naturally.
5. **Length**: About 10-15 exchanges total (approx 3-5 minutes listening).

**Transcript:**
{text}

**Output JSON:**
"""

async def generate_podcast_script(cleaned_text: str, api_key: str = None) -> List[Dict]:
    """
    Generates a podcast script from the cleaned text using Gemini.
    """
    key_to_use = api_key or GEMINI_API_KEY
    if not key_to_use:
        raise ValueError("GEMINI_API_KEY not found. Please checks your .env or provide an API key.")

    genai.configure(api_key=key_to_use)
    model = genai.GenerativeModel('gemini-2.0-flash') # Logic: fast next-gen model
    
    # Chunking? If text is huge, we might need to summarize first. 
    # For now, assuming cleaned_text fits in context (1M tokens).
    
    try:
        response = model.generate_content(
            PODCAST_PROMPT.format(text=cleaned_text),
            generation_config={"response_mime_type": "application/json"}
        )
        
        script = json.loads(response.text)
        
        # Add voice mapping
        for line in script:
            if line["speaker"] == "Prem":
                line["voice"] = "th-TH-PremwadeeNeural"
            else:
                line["voice"] = "th-TH-NiwatNeural"
                
        return script
    except Exception as e:
        print(f"Error generating script: {e}")
        # Fallback dummy script if API fails
        return [
            {"speaker": "Prem", "text": "ขออภัยค่ะ เกิดข้อผิดพลาดในการสร้างสคริปต์", "voice": "th-TH-PremwadeeNeural"},
            {"speaker": "Niwat", "text": "กรุณาลองใหม่อีกครั้งนะครับ", "voice": "th-TH-NiwatNeural"}
        ]

async def generate_audio_file(text: str, voice: str) -> str:
    """
    Generates audio file using Edge TTS and returns the path.
    """
    # Create temp directory if not exists
    script_dir = os.path.dirname(os.path.abspath(__file__))
    output_dir = os.path.join(script_dir, "temp_audio")
    os.makedirs(output_dir, exist_ok=True)
    
    # Unique filename based on hash or random
    import hashlib
    h = hashlib.md5(f"{text}{voice}".encode()).hexdigest()
    filename = f"{output_dir}/{h}.mp3"
    
    if os.path.exists(filename):
        return filename
        
    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(filename)
    
    return filename
