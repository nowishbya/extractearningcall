"""
FastAPI server for the Earnings Call Text Processor.
Serves the frontend and provides API endpoints for extraction and PDF generation.
"""

import os
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, Response, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, List, Dict, Tuple

from extractor import extract_conversation
from ai_extractor import ai_extract_conversation
from pdf_generator import generate_pdf, generate_preview_html
from translator import translate_transcript
from vocab_explainer import explain_term
from qa_explainer import explain_qa
from storage import storage

app = FastAPI(title="Earnings Call Processor")

# CORS for development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ExtractRequest(BaseModel):
    raw_text: str
    use_ai: Optional[bool] = False
    api_key: Optional[str] = None


class PDFRequest(BaseModel):
    cleaned_text: str
    company_name: Optional[str] = "Earnings Call Transcript"
    vocab_list: Optional[List[Dict[str, str]]] = []
    call_date: Optional[str] = ""


class TranslateRequest(BaseModel):
    cleaned_text: str
    api_key: Optional[str] = None


@app.post("/api/extract")
async def extract_endpoint(req: ExtractRequest):
    """Extract conversation from messy earnings call text."""
    if not req.raw_text.strip():
        return JSONResponse(
            status_code=400,
            content={"error": "No text provided."},
        )

    try:
        if req.use_ai:
            result = await ai_extract_conversation(req.raw_text, req.api_key)
        else:
            result = await extract_conversation(req.raw_text)
        return result
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={"error": f"Extraction failed: {str(e)}"},
        )


@app.post("/api/pdf")
async def pdf_endpoint(req: PDFRequest):
    """Generate PDF from cleaned earnings call text."""
    if not req.cleaned_text.strip():
        return JSONResponse(
            status_code=400,
            content={"error": "No cleaned text provided."},
        )

    pdf_bytes = generate_pdf(
        cleaned_text=req.cleaned_text,
        company_name=req.company_name or "Earnings Call Transcript",
        call_date=req.call_date or "",
        vocab_list=req.vocab_list,
    )

    return Response(
        content=bytes(pdf_bytes),
        media_type="application/pdf",
        headers={
            "Content-Disposition": "attachment; filename=earnings_call_transcript.pdf"
        },
    )


@app.post("/api/preview")
async def preview_endpoint(req: PDFRequest):
    """Return HTML preview of the formatted transcript."""
    if not req.cleaned_text.strip():
        return JSONResponse(status_code=400, content={"error": "No text provided."})
    html = generate_preview_html(req.cleaned_text)
    return {"html": html}


@app.post("/api/translate")
async def translate_endpoint(req: TranslateRequest):
    """Translate cleaned transcript from English to Thai using Gemini."""
    if not req.cleaned_text.strip():
        return JSONResponse(status_code=400, content={"error": "No text provided."})

    try:
        result = await translate_transcript(req.cleaned_text, req.api_key)
        return result
    except ValueError as e:
        return JSONResponse(status_code=400, content={"error": str(e)})
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": f"Translation failed: {str(e)}"})


class ExplainRequest(BaseModel):
    term: str
    context: Optional[str] = ""
    api_key: Optional[str] = None


class ExplainBatchRequest(BaseModel):
    terms: List[Dict[str, str]]  # [{"term": "...", "context": "..."}, ...]
    api_key: Optional[str] = None


@app.post("/api/explain")
async def explain_endpoint(req: ExplainRequest):
    """Explain a financial/technical term simply using Gemini."""
    if not req.term.strip():
        return JSONResponse(status_code=400, content={"error": "No term provided."})

    try:
        result = await explain_term(req.term, req.context or "", req.api_key)
        return result
    except ValueError as e:
        return JSONResponse(status_code=400, content={"error": str(e)})
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": f"Explanation failed: {str(e)}"})


@app.post("/api/explain-batch")
async def explain_batch_endpoint(req: ExplainBatchRequest):
    """Explain multiple terms in a single API call for efficiency."""
    if not req.terms:
        return JSONResponse(status_code=400, content={"error": "No terms provided."})

    try:
        from vocab_explainer import explain_terms_batch
        results = await explain_terms_batch(req.terms, req.api_key)
        return {"explanations": results}
    except ValueError as e:
        return JSONResponse(status_code=400, content={"error": str(e)})
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": f"Batch explanation failed: {str(e)}"})

class TTSRequest(BaseModel):
    thai_text: str
    speaker: Optional[str] = ""


@app.post("/api/explain")
async def explain_endpoint(req: ExplainRequest):
    # ... (existing content) ...
    pass

class QARequest(BaseModel):
    transcript_text: str
    api_key: Optional[str] = None

@app.post("/api/explain-qa")
async def explain_qa_endpoint(req: QARequest):
    result = await explain_qa(req.transcript_text, req.api_key)
    if "error" in result:
        return JSONResponse(status_code=500, content=result)
    return result

@app.post("/api/tts")
async def tts_endpoint(req: TTSRequest):
    # ... (existing content) ...
    pass # placeholder for existing function keeping clean for diff

# --- Transcript Storage Endpoints ---

class TranscriptData(BaseModel):
    id: Optional[str] = None
    title: str
    raw_text: str
    cleaned_text: str
    vocab_list: List[Dict] = []
    translated_blocks: List[Dict] = []  # Changed to Dict to match frontend structure
    current_step: int = 1
    qa_summary: Optional[str] = None
    created_at: Optional[str] = None

@app.get("/api/transcripts")
async def list_transcripts():
    return storage.list_transcripts()

@app.get("/api/transcripts/{transcript_id}")
async def get_transcript(transcript_id: str):
    data = storage.load_transcript(transcript_id)
    if not data:
        return JSONResponse(status_code=404, content={"error": "Transcript not found"})
    return data

@app.post("/api/transcripts")
async def save_transcript(data: TranscriptData):
    transcript_id = storage.save_transcript(data.dict())
    return {"id": transcript_id, "message": "Saved successfully"}

@app.delete("/api/transcripts/{transcript_id}")
async def delete_transcript(transcript_id: str):
    success = storage.delete_transcript(transcript_id)
    if not success:
        return JSONResponse(status_code=404, content={"error": "Transcript not found"})
    return {"message": "Deleted successfully"}
async def tts_endpoint(req: TTSRequest):
    """Generate Thai audio from text using gTTS."""
    if not req.thai_text.strip():
        return JSONResponse(status_code=400, content={"error": "No Thai text provided."})

    try:
        from gtts import gTTS
        import io

        tts = gTTS(text=req.thai_text, lang='th', slow=False)
        audio_buffer = io.BytesIO()
        tts.write_to_fp(audio_buffer)
        audio_buffer.seek(0)

        filename = f"thai_audio_{req.speaker.replace(' ', '_')[:20]}.mp3" if req.speaker else "thai_audio.mp3"

        return Response(
            content=audio_buffer.read(),
            media_type="audio/mpeg",
            headers={
                "Content-Disposition": f'inline; filename="{filename}"'
            },
        )
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": f"TTS failed: {str(e)}"})


# --- Podcast Endpoints ---
from podcast import generate_podcast_script, generate_audio_file

class PodcastRequest(BaseModel):
    cleaned_text: str
    api_key: Optional[str] = None

class AudioGenRequest(BaseModel):
    text: str
    voice: str

@app.post("/api/podcast/script")
async def podcast_script_endpoint(req: PodcastRequest):
    """Generate a podcast script from the transcript."""
    if not req.cleaned_text.strip():
        return JSONResponse(status_code=400, content={"error": "No text provided."})
    
    try:
        script = await generate_podcast_script(req.cleaned_text, req.api_key)
        return {"script": script}
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})

@app.post("/api/podcast/audio")
async def podcast_audio_endpoint(req: AudioGenRequest):
    """Generate audio for a single podcast line."""
    try:
        filepath = await generate_audio_file(req.text, req.voice)
        return FileResponse(filepath, media_type="audio/mpeg")
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})


# Serve frontend static files
# We use a more robust path resolution
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")

print(f"Mounting frontend from: {FRONTEND_DIR}")

if os.path.exists(FRONTEND_DIR):
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="static")
else:
    print(f"WARNING: Frontend directory not found at {FRONTEND_DIR}")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
