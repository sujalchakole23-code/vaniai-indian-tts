"""
Self-Hosted Open-Source Voice Cloning Service for VaniAI (Coqui XTTS-v2).

Run on any GPU server (e.g. free Google Colab T4, Kaggle GPU, RunPod, Modal):
  pip install -r requirements.txt
  uvicorn app:app --host 0.0.0.0 --port 8001

Then set XTTS_ENDPOINT_URL=http://<YOUR_GPU_SERVER>:8001/clone
in the main VaniAI backend environment.
"""

import os
import tempfile
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

app = FastAPI(title="VaniAI Self-Hosted XTTS-v2 Cloning Service", version="1.0.0")

_tts_model = None


def get_model():
    global _tts_model
    if _tts_model is None:
        try:
            import torch
            from TTS.api import TTS
        except ImportError as exc:
            raise RuntimeError(
                "Coqui TTS is not installed. Run: pip install -r requirements.txt"
            ) from exc
        device = "cuda" if torch.cuda.is_available() else "cpu"
        _tts_model = TTS("tts_models/multilingual/multi-dataset/xtts_v2").to(device)
    return _tts_model


@app.get("/health")
def health():
    return {"status": "ok", "model": "xtts_v2", "loaded": _tts_model is not None}


@app.post("/clone")
async def clone_voice(
    text: str = Form(...),
    language: str = Form("hi"),
    speaker_wav: UploadFile = File(...),
):
    if not text.strip():
        raise HTTPException(status_code=400, detail="Text cannot be empty.")

    with tempfile.TemporaryDirectory() as tmpdir:
        ref_path = Path(tmpdir) / (speaker_wav.filename or "sample.wav")
        out_path = Path(tmpdir) / "cloned_output.wav"

        data = await speaker_wav.read()
        if not data:
            raise HTTPException(status_code=400, detail="Uploaded voice sample is empty.")
        ref_path.write_bytes(data)

        try:
            model = get_model()
            model.tts_to_file(
                text=text.strip(),
                speaker_wav=str(ref_path),
                language=language,
                file_path=str(out_path),
            )
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"XTTS-v2 synthesis failed: {exc}")

        if not out_path.exists() or out_path.stat().st_size == 0:
            raise HTTPException(status_code=500, detail="Cloning service returned empty audio.")

        # Copy to a persistent temp file before returning FileResponse
        final_fd, final_name = tempfile.mkstemp(suffix=".wav")
        os.close(final_fd)
        Path(final_name).write_bytes(out_path.read_bytes())

        return FileResponse(
            path=final_name,
            media_type="audio/wav",
            filename="VaniAI_Cloned_Voice.wav",
        )
