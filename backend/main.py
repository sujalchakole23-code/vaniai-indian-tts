import json
import os
import re
import secrets
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from database import (
    AUDIO_DIR,
    get_db,
    hash_password,
    init_db,
    utc_now_iso,
    verify_password,
)
from tts_providers import (
    generate_speech_edge_tts,
    get_preview_text,
    get_provider_status,
)

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"
PREVIEW_DIR = AUDIO_DIR / "previews"
PREVIEW_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(
    title="VaniAI — Indian AI Voice Generator API",
    version="1.0.0",
    description="Free-mode Indian AI Text-to-Speech platform with pluggable TTS providers and future-ready subscription architecture.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Simple in-memory rate limiter (requests per 60s window)
_rate_buckets: dict[str, list[float]] = defaultdict(list)


def check_rate_limit(key: str, max_requests: int = 30, window_seconds: int = 60) -> None:
    now = time.time()
    bucket = [t for t in _rate_buckets[key] if now - t < window_seconds]
    if len(bucket) >= max_requests:
        raise HTTPException(
            status_code=429,
            detail="Too many requests. Please wait a moment and try again.",
        )
    bucket.append(now)
    _rate_buckets[key] = bucket


@app.on_event("startup")
def on_startup():
    init_db()


# ----------------- Helpers -----------------

def get_setting(conn, key: str, default: str = "") -> str:
    row = conn.execute("SELECT value FROM system_settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def create_session(conn, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    expires = now + timedelta(days=7)
    conn.execute(
        "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (token, user_id, now.isoformat(), expires.isoformat()),
    )
    return token


def sanitize_user(row) -> dict:
    return {
        "id": row["id"],
        "email": row["email"],
        "name": row["name"],
        "auth_provider": row["auth_provider"],
        "role": row["role"],
        "free_credits": row["free_credits"],
        "max_free_credits": row["max_free_credits"],
        "is_active": bool(row["is_active"]),
        "created_at": row["created_at"],
    }


def get_current_user(authorization: Optional[str] = Header(default=None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required. Please log in.")
    token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise HTTPException(status_code=401, detail="Invalid session token.")

    with get_db() as conn:
        row = conn.execute(
            """SELECT u.*, s.expires_at FROM sessions s
               JOIN users u ON u.id = s.user_id
               WHERE s.token = ?""",
            (token,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=401, detail="Session expired or invalid. Please log in again.")
        if datetime.fromisoformat(row["expires_at"]) < datetime.now(timezone.utc):
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
            raise HTTPException(status_code=401, detail="Session expired. Please log in again.")
        if not row["is_active"]:
            raise HTTPException(status_code=403, detail="Your account has been suspended. Contact support.")
        return sanitize_user(row)


def require_admin(user: dict = Depends(get_current_user)):
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Admin access required.")
    return user


def log_api_event(conn, user_id: Optional[int], provider: str, action: str, status_str: str, chars_count: int = 0, error_message: Optional[str] = None):
    conn.execute(
        """INSERT INTO api_logs (user_id, provider, action, status, error_message, chars_count, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (user_id, provider, action, status_str, error_message, chars_count, utc_now_iso()),
    )


def validate_email(email: str) -> str:
    cleaned = email.strip().lower()
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", cleaned):
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    return cleaned


# ----------------- Pydantic Schemas -----------------

class SignupRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    email: str
    password: str = Field(..., min_length=6, max_length=128)


class LoginRequest(BaseModel):
    email: str
    password: str


class ForgotPasswordRequest(BaseModel):
    email: str


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str = Field(..., min_length=6, max_length=128)


class UpdateProfileRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(..., min_length=6, max_length=128)


class GenerateTTSRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=20000)
    language_code: str
    voice_id: str
    speed: float = Field(default=1.0, ge=0.5, le=2.0)
    pitch: int = Field(default=0, ge=-15, le=15)
    style: str = Field(default="neutral", max_length=40)


class PreviewTTSRequest(BaseModel):
    voice_id: str
    language_code: str


class AdminToggleRequest(BaseModel):
    enabled: bool


class AdminPlanUpdateRequest(BaseModel):
    price_inr: Optional[int] = Field(default=None, ge=0)
    active: Optional[bool] = None
    features: Optional[list[str]] = None


class AdminUserUpdateRequest(BaseModel):
    is_active: Optional[bool] = None
    free_credits: Optional[int] = Field(default=None, ge=0, le=10000)


# ----------------- Public / System Routes -----------------

@app.get("/api/health")
def health():
    with get_db() as conn:
        free_mode = get_setting(conn, "free_mode", "true") == "true"
        payments_enabled = get_setting(conn, "payments_enabled", "false") == "true"
        voice_cloning_enabled = get_setting(conn, "voice_cloning_enabled", "false") == "true"
    return {
        "status": "ok",
        "brand": "VaniAI",
        "free_mode": free_mode,
        "payments_enabled": payments_enabled,
        "voice_cloning_enabled": voice_cloning_enabled,
        "google_oauth_configured": bool(os.getenv("GOOGLE_CLIENT_ID")),
        "providers": get_provider_status(),
    }


@app.get("/api/languages")
def list_languages():
    with get_db() as conn:
        rows = conn.execute(
            "SELECT code, name, native_name, enabled FROM languages WHERE enabled = 1 ORDER BY name"
        ).fetchall()
    return {"languages": [dict(r) for r in rows]}


@app.get("/api/voices")
def list_voices(language_code: Optional[str] = None):
    with get_db() as conn:
        if language_code:
            rows = conn.execute(
                """SELECT v.* FROM voices v
                   JOIN languages l ON l.code = v.language_code
                   WHERE v.enabled = 1 AND l.enabled = 1 AND v.language_code = ?
                   ORDER BY v.gender, v.name""",
                (language_code,),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT v.* FROM voices v
                   JOIN languages l ON l.code = v.language_code
                   WHERE v.enabled = 1 AND l.enabled = 1
                   ORDER BY v.language, v.gender, v.name"""
            ).fetchall()
    return {"voices": [dict(r) for r in rows]}


@app.get("/api/plans")
def list_plans():
    """Returns future subscription plan configuration. Always inactive in FREE MODE."""
    with get_db() as conn:
        payments_enabled = get_setting(conn, "payments_enabled", "false") == "true"
        rows = conn.execute("SELECT * FROM subscription_plans ORDER BY price_inr ASC").fetchall()
    plans = []
    for r in rows:
        plans.append({
            "id": r["id"],
            "name": r["name"],
            "price_inr": r["price_inr"],
            "billing_cycle": r["billing_cycle"],
            "features": json.loads(r["features_json"]),
            "active": bool(r["active"]) and payments_enabled,
        })
    return {"payments_enabled": payments_enabled, "free_mode": True, "plans": plans}


# ----------------- Auth Routes -----------------

@app.post("/api/auth/signup", status_code=201)
def signup(payload: SignupRequest, request: Request):
    check_rate_limit(f"signup:{request.client.host if request.client else 'unknown'}", max_requests=10)
    email = validate_email(payload.email)
    name = payload.name.strip()

    with get_db() as conn:
        existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing:
            raise HTTPException(status_code=409, detail="An account with this email already exists. Please log in.")

        default_credits = int(get_setting(conn, "default_free_credits", "3"))
        cur = conn.execute(
            """INSERT INTO users (email, name, password_hash, auth_provider, role, free_credits, max_free_credits, is_active, created_at)
               VALUES (?, ?, ?, 'email', 'user', ?, ?, 1, ?)""",
            (email, name, hash_password(payload.password), default_credits, default_credits, utc_now_iso()),
        )
        user_id = cur.lastrowid
        token = create_session(conn, user_id)
        user_row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return {"token": token, "user": sanitize_user(user_row)}


@app.post("/api/auth/login")
def login(payload: LoginRequest, request: Request):
    check_rate_limit(f"login:{request.client.host if request.client else 'unknown'}", max_requests=20)
    email = validate_email(payload.email)

    with get_db() as conn:
        user_row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if not user_row or not verify_password(payload.password, user_row["password_hash"]):
            raise HTTPException(status_code=401, detail="Invalid email or password.")
        if not user_row["is_active"]:
            raise HTTPException(status_code=403, detail="Your account has been suspended.")
        token = create_session(conn, user_row["id"])
    return {"token": token, "user": sanitize_user(user_row)}


@app.post("/api/auth/logout")
def logout(authorization: Optional[str] = Header(default=None)):
    if authorization and authorization.startswith("Bearer "):
        token = authorization.split(" ", 1)[1].strip()
        with get_db() as conn:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
    return {"message": "Logged out securely."}


@app.post("/api/auth/google/status")
def google_oauth_status():
    configured = bool(os.getenv("GOOGLE_CLIENT_ID"))
    return {
        "configured": configured,
        "message": (
            "Google Login is configured."
            if configured
            else "Google Login requires GOOGLE_CLIENT_ID in the server environment. Please use Email Signup / Login in the meantime."
        ),
    }


@app.post("/api/auth/forgot-password")
def forgot_password(payload: ForgotPasswordRequest):
    email = validate_email(payload.email)
    with get_db() as conn:
        user_row = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        reset_token = None
        if user_row:
            reset_token = secrets.token_urlsafe(24)
            expires = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()
            conn.execute(
                "INSERT INTO password_resets (token, user_id, expires_at, used) VALUES (?, ?, ?, 0)",
                (reset_token, user_row["id"], expires),
            )
    # In production, send reset_token via SMTP instead of returning it.
    # For local free-mode testing without SMTP, return dev_reset_token clearly.
    resp = {"message": "If an account exists for that email, a password reset link has been generated."}
    if reset_token:
        resp["dev_reset_token"] = reset_token
    return resp


@app.post("/api/auth/reset-password")
def reset_password(payload: ResetPasswordRequest):
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM password_resets WHERE token = ? AND used = 0",
            (payload.token.strip(),),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=400, detail="Invalid or already used reset token.")
        if datetime.fromisoformat(row["expires_at"]) < datetime.now(timezone.utc):
            raise HTTPException(status_code=400, detail="Reset token has expired. Request a new one.")

        conn.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (hash_password(payload.new_password), row["user_id"]),
        )
        conn.execute("UPDATE password_resets SET used = 1 WHERE token = ?", (row["token"],))
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (row["user_id"],))
    return {"message": "Password reset successfully. Please log in with your new password."}


@app.get("/api/auth/me")
def get_me(user: dict = Depends(get_current_user)):
    with get_db() as conn:
        audio_count = conn.execute(
            "SELECT COUNT(*) AS cnt FROM audio_history WHERE user_id = ? AND status = 'completed'",
            (user["id"],),
        ).fetchone()["cnt"]
    return {"user": user, "total_generated": audio_count}


@app.put("/api/auth/profile")
def update_profile(payload: UpdateProfileRequest, user: dict = Depends(get_current_user)):
    name = payload.name.strip()
    with get_db() as conn:
        conn.execute("UPDATE users SET name = ? WHERE id = ?", (name, user["id"]))
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
    return {"user": sanitize_user(row)}


@app.post("/api/auth/change-password")
def change_password(payload: ChangePasswordRequest, user: dict = Depends(get_current_user)):
    with get_db() as conn:
        row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user["id"],)).fetchone()
        if not verify_password(payload.current_password, row["password_hash"]):
            raise HTTPException(status_code=400, detail="Current password is incorrect.")
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (hash_password(payload.new_password), user["id"]),
        )
    return {"message": "Password updated successfully."}


# ----------------- TTS Studio Routes -----------------

@app.post("/api/tts/preview")
async def preview_voice(payload: PreviewTTSRequest, request: Request):
    check_rate_limit(f"preview:{request.client.host if request.client else 'unknown'}", max_requests=25)
    with get_db() as conn:
        voice = conn.execute(
            "SELECT * FROM voices WHERE id = ? AND enabled = 1",
            (payload.voice_id,),
        ).fetchone()
        if not voice:
            raise HTTPException(status_code=404, detail="Selected voice is not available.")

    safe_name = re.sub(r"[^a-zA-Z0-9_-]", "_", voice["id"])
    preview_path = PREVIEW_DIR / f"{safe_name}.mp3"

    if not preview_path.exists() or preview_path.stat().st_size == 0:
        sample_text = get_preview_text(voice["language_code"])
        try:
            await generate_speech_edge_tts(
                text=sample_text,
                voice_id=voice["short_name"],
                output_path=preview_path,
                speed=1.0,
                pitch=0,
            )
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Failed to generate voice preview: {exc}")

    return FileResponse(
        path=str(preview_path),
        media_type="audio/mpeg",
        filename=f"{voice['name'].lower()}_preview.mp3",
    )


@app.post("/api/tts/generate")
async def generate_audio(payload: GenerateTTSRequest, user: dict = Depends(get_current_user)):
    check_rate_limit(f"gen:{user['id']}", max_requests=10)
    text = payload.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Please enter or paste your script before generating audio.")

    with get_db() as conn:
        max_chars = int(get_setting(conn, "max_free_chars", "900"))
        if user["role"] != "admin" and len(text) > max_chars:
            raise HTTPException(
                status_code=400,
                detail=f"Free mode supports up to {max_chars} characters per audio (~1 minute). Current script: {len(text)} characters.",
            )

        fresh_user = conn.execute("SELECT free_credits, role FROM users WHERE id = ?", (user["id"],)).fetchone()
        if fresh_user["role"] != "admin" and fresh_user["free_credits"] <= 0:
            raise HTTPException(
                status_code=403,
                detail="You have used all 3 free audio generations. Free credits cannot be reset.",
            )

        voice = conn.execute(
            """SELECT v.*, l.name AS lang_name FROM voices v
               JOIN languages l ON l.code = v.language_code
               WHERE v.id = ? AND v.enabled = 1 AND l.enabled = 1""",
            (payload.voice_id,),
        ).fetchone()
        if not voice:
            raise HTTPException(status_code=404, detail="Selected voice or language is currently unavailable.")

    filename = f"user_{user['id']}_{int(time.time())}_{secrets.token_hex(4)}.mp3"
    output_path = AUDIO_DIR / filename

    try:
        meta = await generate_speech_edge_tts(
            text=text,
            voice_id=voice["short_name"],
            output_path=output_path,
            speed=payload.speed,
            pitch=payload.pitch,
        )
    except Exception as exc:
        if output_path.exists():
            output_path.unlink(missing_ok=True)
        with get_db() as conn:
            conn.execute(
                """INSERT INTO audio_history
                   (user_id, text, language_code, language_name, voice_id, voice_name, speed, pitch, style,
                    duration_seconds, file_path, file_size, provider, status, error_message, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, '', 0, 'edge-tts', 'failed', ?, ?)""",
                (
                    user["id"], text, voice["language_code"], voice["lang_name"],
                    voice["id"], voice["name"], payload.speed, payload.pitch, payload.style,
                    str(exc), utc_now_iso(),
                ),
            )
            log_api_event(conn, user["id"], "edge-tts", "generate", "failed", len(text), str(exc))
        raise HTTPException(status_code=502, detail=f"Audio generation failed: {exc}. No credit was deducted.")

    # Deduct credit ONLY after successful generation
    with get_db() as conn:
        if user["role"] != "admin":
            conn.execute(
                "UPDATE users SET free_credits = CASE WHEN free_credits > 0 THEN free_credits - 1 ELSE 0 END WHERE id = ?",
                (user["id"],),
            )
        cur = conn.execute(
            """INSERT INTO audio_history
               (user_id, text, language_code, language_name, voice_id, voice_name, speed, pitch, style,
                duration_seconds, file_path, file_size, provider, status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'completed', ?)""",
            (
                user["id"], text, voice["language_code"], voice["lang_name"],
                voice["id"], voice["name"], payload.speed, payload.pitch, payload.style,
                meta["duration_seconds"], filename, meta["file_size"], meta["provider"], utc_now_iso(),
            ),
        )
        audio_id = cur.lastrowid
        log_api_event(conn, user["id"], meta["provider"], "generate", "success", len(text))
        remaining = conn.execute("SELECT free_credits FROM users WHERE id = ?", (user["id"],)).fetchone()["free_credits"]

    return {
        "audio": {
            "id": audio_id,
            "language_code": voice["language_code"],
            "language_name": voice["lang_name"],
            "voice_id": voice["id"],
            "voice_name": voice["name"],
            "duration_seconds": meta["duration_seconds"],
            "file_size": meta["file_size"],
            "provider": meta["provider"],
            "play_url": f"/api/audio/{audio_id}/stream",
            "download_url": f"/api/audio/{audio_id}/download",
            "created_at": utc_now_iso(),
        },
        "remaining_credits": remaining,
    }


# ----------------- Audio History & File Routes -----------------

@app.get("/api/audio/history")
def audio_history(user: dict = Depends(get_current_user)):
    with get_db() as conn:
        rows = conn.execute(
            """SELECT id, text, language_code, language_name, voice_id, voice_name, speed, pitch, style,
                      duration_seconds, file_size, provider, status, error_message, created_at
               FROM audio_history
               WHERE user_id = ?
               ORDER BY id DESC LIMIT 100""",
            (user["id"],),
        ).fetchall()
    items = []
    for r in rows:
        item = dict(r)
        item["play_url"] = f"/api/audio/{r['id']}/stream"
        item["download_url"] = f"/api/audio/{r['id']}/download"
        items.append(item)
    return {"history": items}


def _get_authorized_audio_path(audio_id: int, user: dict) -> tuple[Path, dict]:
    with get_db() as conn:
        row = conn.execute("SELECT * FROM audio_history WHERE id = ?", (audio_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Audio file not found.")
    if row["user_id"] != user["id"] and user["role"] != "admin":
        raise HTTPException(status_code=403, detail="You do not have access to this audio file.")
    if row["status"] != "completed" or not row["file_path"]:
        raise HTTPException(status_code=404, detail="Audio file is unavailable.")
    path = (AUDIO_DIR / row["file_path"]).resolve()
    if not str(path).startswith(str(AUDIO_DIR.resolve())) or not path.exists():
        raise HTTPException(status_code=404, detail="Audio file missing on server.")
    return path, dict(row)


@app.get("/api/audio/{audio_id}/stream")
def stream_audio(audio_id: int, token: Optional[str] = None, authorization: Optional[str] = Header(default=None)):
    # Allow bearer token via header or ?token= query param for HTML <audio> tag compatibility
    auth_header = authorization or (f"Bearer {token}" if token else None)
    user = get_current_user(auth_header)
    path, row = _get_authorized_audio_path(audio_id, user)
    return FileResponse(path=str(path), media_type="audio/mpeg")


@app.get("/api/audio/{audio_id}/download")
def download_audio(audio_id: int, token: Optional[str] = None, authorization: Optional[str] = Header(default=None)):
    auth_header = authorization or (f"Bearer {token}" if token else None)
    user = get_current_user(auth_header)
    path, row = _get_authorized_audio_path(audio_id, user)
    safe_voice = re.sub(r"[^a-zA-Z0-9_-]", "", row["voice_name"])
    return FileResponse(
        path=str(path),
        media_type="audio/mpeg",
        filename=f"VaniAI_{safe_voice}_{row['id']}.mp3",
    )


@app.delete("/api/audio/{audio_id}")
def delete_audio(audio_id: int, user: dict = Depends(get_current_user)):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM audio_history WHERE id = ?", (audio_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Audio record not found.")
        if row["user_id"] != user["id"] and user["role"] != "admin":
            raise HTTPException(status_code=403, detail="Unauthorized to delete this audio.")
        if row["file_path"]:
            file_path = (AUDIO_DIR / row["file_path"]).resolve()
            if str(file_path).startswith(str(AUDIO_DIR.resolve())) and file_path.exists():
                file_path.unlink(missing_ok=True)
        conn.execute("DELETE FROM audio_history WHERE id = ?", (audio_id,))
    return {"message": "Audio deleted successfully."}


# ----------------- Voice Cloning (Self-Hosted XTTS-v2) -----------------

@app.post("/api/voice-cloning/synthesize")
async def synthesize_cloned_voice(
    text: str = Form(...),
    language: str = Form("hi"),
    speaker_wav: UploadFile = File(...),
    user: dict = Depends(get_current_user),
):
    if user["role"] != "admin":
        raise HTTPException(
            status_code=403,
            detail="Voice Cloning is currently enabled for Admin testing only.",
        )

    endpoint = os.getenv("XTTS_ENDPOINT_URL", "").strip()
    if not endpoint:
        raise HTTPException(
            status_code=503,
            detail=(
                "Self-hosted XTTS-v2 GPU server is not connected yet. "
                "Start cloning_service/app.py on a free Google Colab/Kaggle GPU or RunPod, "
                "then set XTTS_ENDPOINT_URL=http://<YOUR_GPU_URL>:8001/clone and restart the backend."
            ),
        )

    audio_bytes = await speaker_wav.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Uploaded voice sample is empty.")

    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(
                endpoint,
                data={"text": text.strip(), "language": language},
                files={"speaker_wav": (speaker_wav.filename or "sample.wav", audio_bytes, speaker_wav.content_type or "audio/wav")},
            )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Could not reach XTTS-v2 service: {exc}")

    if resp.status_code != 200:
        raise HTTPException(status_code=502, detail=f"XTTS-v2 error ({resp.status_code}): {resp.text[:300]}")

    return Response(
        content=resp.content,
        media_type=resp.headers.get("content-type", "audio/wav"),
        headers={"Content-Disposition": 'attachment; filename="VaniAI_Cloned_Voice.wav"'},
    )


# ----------------- Admin Routes -----------------

@app.get("/api/admin/overview")
def admin_overview(admin: dict = Depends(require_admin)):
    with get_db() as conn:
        users_cnt = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
        audios_cnt = conn.execute("SELECT COUNT(*) AS c FROM audio_history WHERE status='completed'").fetchone()["c"]
        failed_cnt = conn.execute("SELECT COUNT(*) AS c FROM audio_history WHERE status='failed'").fetchone()["c"]
        total_chars = conn.execute("SELECT COALESCE(SUM(LENGTH(text)), 0) AS c FROM audio_history WHERE status='completed'").fetchone()["c"]
        voices_cnt = conn.execute("SELECT COUNT(*) AS c FROM voices WHERE enabled=1").fetchone()["c"]
        langs_cnt = conn.execute("SELECT COUNT(*) AS c FROM languages WHERE enabled=1").fetchone()["c"]
        recent_logs = conn.execute("SELECT * FROM api_logs ORDER BY id DESC LIMIT 30").fetchall()
    return {
        "stats": {
            "total_users": users_cnt,
            "completed_audios": audios_cnt,
            "failed_generations": failed_cnt,
            "total_characters_synthesized": total_chars,
            "enabled_voices": voices_cnt,
            "enabled_languages": langs_cnt,
            "free_mode": True,
            "payments_enabled": False,
        },
        "providers": get_provider_status(),
        "logs": [dict(l) for l in recent_logs],
    }


@app.get("/api/admin/users")
def admin_users(admin: dict = Depends(require_admin)):
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM users ORDER BY id DESC").fetchall()
    return {"users": [sanitize_user(r) for r in rows]}


@app.patch("/api/admin/users/{user_id}")
def admin_update_user(user_id: int, payload: AdminUserUpdateRequest, admin: dict = Depends(require_admin)):
    with get_db() as conn:
        target = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not target:
            raise HTTPException(status_code=404, detail="User not found.")
        if payload.is_active is not None:
            conn.execute("UPDATE users SET is_active = ? WHERE id = ?", (1 if payload.is_active else 0, user_id))
        if payload.free_credits is not None:
            conn.execute("UPDATE users SET free_credits = ? WHERE id = ?", (payload.free_credits, user_id))
        updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return {"user": sanitize_user(updated)}


@app.get("/api/admin/audios")
def admin_audios(admin: dict = Depends(require_admin)):
    with get_db() as conn:
        rows = conn.execute(
            """SELECT a.id, a.user_id, u.email AS user_email, a.language_name, a.voice_name,
                      a.duration_seconds, a.file_size, a.status, a.error_message, a.provider, a.created_at
               FROM audio_history a
               LEFT JOIN users u ON u.id = a.user_id
               ORDER BY a.id DESC LIMIT 100"""
        ).fetchall()
    return {"audios": [dict(r) for r in rows]}


@app.get("/api/admin/voices")
def admin_list_voices(admin: dict = Depends(require_admin)):
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM voices ORDER BY language, name").fetchall()
    return {"voices": [dict(r) for r in rows]}


@app.patch("/api/admin/voices/{voice_id}")
def admin_toggle_voice(voice_id: str, payload: AdminToggleRequest, admin: dict = Depends(require_admin)):
    with get_db() as conn:
        conn.execute("UPDATE voices SET enabled = ? WHERE id = ?", (1 if payload.enabled else 0, voice_id))
    return {"voice_id": voice_id, "enabled": payload.enabled}


@app.get("/api/admin/languages")
def admin_list_languages(admin: dict = Depends(require_admin)):
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM languages ORDER BY name").fetchall()
    return {"languages": [dict(r) for r in rows]}


@app.patch("/api/admin/languages/{code}")
def admin_toggle_language(code: str, payload: AdminToggleRequest, admin: dict = Depends(require_admin)):
    with get_db() as conn:
        conn.execute("UPDATE languages SET enabled = ? WHERE code = ?", (1 if payload.enabled else 0, code))
    return {"code": code, "enabled": payload.enabled}


@app.patch("/api/admin/plans/{plan_id}")
def admin_update_plan(plan_id: str, payload: AdminPlanUpdateRequest, admin: dict = Depends(require_admin)):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM subscription_plans WHERE id = ?", (plan_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Plan not found.")
        price = payload.price_inr if payload.price_inr is not None else row["price_inr"]
        active = 1 if payload.active else 0 if payload.active is not None else row["active"]
        features_json = json.dumps(payload.features) if payload.features is not None else row["features_json"]
        conn.execute(
            "UPDATE subscription_plans SET price_inr = ?, active = ?, features_json = ? WHERE id = ?",
            (price, active, features_json, plan_id),
        )
    return {"message": "Future plan configuration updated. Note: Payments remain disabled in Free Mode."}


# ----------------- Frontend Static Serving -----------------

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/{full_path:path}")
def serve_spa(full_path: str):
    if full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="API endpoint not found.")
    candidate = (FRONTEND_DIR / full_path).resolve()
    if full_path and candidate.is_file() and str(candidate).startswith(str(FRONTEND_DIR.resolve())):
        return FileResponse(str(candidate))
    index_file = FRONTEND_DIR / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    return JSONResponse({"message": "VaniAI backend is running. Frontend index.html not found."})
