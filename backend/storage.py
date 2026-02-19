
import os
import json
import uuid
from typing import List, Dict, Optional
from datetime import datetime

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")

class FileStorage:
    def __init__(self):
        os.makedirs(DATA_DIR, exist_ok=True)

    def _get_path(self, transcript_id: str) -> str:
        return os.path.join(DATA_DIR, f"{transcript_id}.json")

    def save_transcript(self, data: Dict) -> str:
        """Save transcript data. returns ID."""
        if not data.get("id"):
            data["id"] = str(uuid.uuid4())
            data["created_at"] = datetime.now().isoformat()
        
        data["updated_at"] = datetime.now().isoformat()
        
        file_path = self._get_path(data["id"])
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            
        return data["id"]

    def load_transcript(self, transcript_id: str) -> Optional[Dict]:
        file_path = self._get_path(transcript_id)
        if not os.path.exists(file_path):
            return None
            
        with open(file_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def list_transcripts(self) -> List[Dict]:
        """List summaries of all transcripts."""
        transcripts = []
        if not os.path.exists(DATA_DIR):
            return []
            
        for filename in os.listdir(DATA_DIR):
            if filename.endswith(".json"):
                try:
                    with open(os.path.join(DATA_DIR, filename), "r", encoding="utf-8") as f:
                        data = json.load(f)
                        # Summary only
                        transcripts.append({
                            "id": data.get("id"),
                            "title": data.get("title", "Untitled Transcript"),
                            "date": data.get("created_at"),
                            "preview": (data.get("cleaned_text") or "")[:100]
                        })
                except Exception:
                    continue
        
        # Sort by date descending
        transcripts.sort(key=lambda x: x.get("date") or "", reverse=True)
        return transcripts

    def delete_transcript(self, transcript_id: str) -> bool:
        file_path = self._get_path(transcript_id)
        if os.path.exists(file_path):
            os.remove(file_path)
            return True
        return False

storage = FileStorage()
