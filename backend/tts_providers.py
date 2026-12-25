"""
Pluggable Indian TTS Provider Layer for VaniAI.

Active FREE provider (zero API key required):
- edge-tts: Real Microsoft Neural voices for Hindi, Marathi, Indian English,
  Tamil, Telugu, Bengali, Gujarati, Kannada, Malayalam, and Urdu (India).

Future optional providers (activate later via environment variables):
- Sarvam AI (SARVAM_API_KEY)
- AI4Bharat (AI4BHARAT_ENDPOINT_URL)
- Google Cloud TTS (GOOGLE_TTS_API_KEY)
"""

import os
from pathlib import Path
import edge_tts
from mutagen.mp3 import MP3


def get_mp3_duration(file_path: Path) -> float:
    try:
        audio = MP3(str(file_path))
        return round(float(audio.info.length), 2)
    except Exception:
        return 0.0


def _speed_to_rate_str(speed: float) -> str:
    """Convert multiplier (0.5..2.0) to edge-tts rate string ('-50%'..'+100%')."""
    clamped = max(0.5, min(2.0, float(speed)))
    pct = int(round((clamped - 1.0) * 100))
    return f"{pct:+d}%"


def _pitch_to_hz_str(pitch: int) -> str:
    """Convert integer Hz offset (-15..+15) to edge-tts pitch string."""
    clamped = max(-15, min(15, int(pitch)))
    return f"{clamped:+d}Hz"


async def generate_speech_edge_tts(
    text: str,
    voice_id: str,
    output_path: Path,
    speed: float = 1.0,
    pitch: int = 0,
) -> dict:
    rate = _speed_to_rate_str(speed)
    pitch_str = _pitch_to_hz_str(pitch)

    communicate = edge_tts.Communicate(
        text=text,
        voice=voice_id,
        rate=rate,
        pitch=pitch_str,
    )
    await communicate.save(str(output_path))

    if not output_path.exists() or output_path.stat().st_size == 0:
        raise RuntimeError("TTS provider returned empty audio file.")

    duration = get_mp3_duration(output_path)
    return {
        "provider": "edge-tts",
        "duration_seconds": duration,
        "file_size": output_path.stat().st_size,
    }


PREVIEW_SAMPLES = {
    "hi-IN": "नमस्ते! मैं वाणी एआई की आवाज़ हूँ। आप मुझसे हिन्दी में शानदार ऑडियो बना सकते हैं।",
    "mr-IN": "नमस्कार! मी वाणी एआय चा आवाज आहे. तुम्ही मराठीत सुंदर ऑडिओ तयार करू शकता.",
    "en-IN": "Hello! I am an Indian AI voice from VaniAI. Turn your script into natural speech in seconds.",
    "ta-IN": "வணக்கம்! நான் வாணி ஏஐ குரல். உங்கள் உரையை இயல்பான தமிழில் ஒலியாக மாற்றலாம்.",
    "te-IN": "నమస్కారం! నేను వాణి ఏఐ వాయిస్. మీ స్క్రిప్ట్‌ను సహజమైన తెలుగు ఆడియోగా మార్చండి.",
    "bn-IN": "নমস্কার! আমি বাণী এআই ভয়েস। আপনার স্ক্রিপ্টকে সুন্দর বাংলা অডিওতে রূপান্তর করুন।",
    "gu-IN": "નમસ્તે! હું વાણી એઆઈ વોઇસ છું. તમે ગુજરાતીમાં સુંદર ઓડિયો બનાવી શકો છો.",
    "kn-IN": "ನಮಸ್ಕಾರ! ನಾನು ವಾಣಿ ಎಐ ಧ್ವನಿ. ನಿಮ್ಮ ಸ್ಕ್ರಿಪ್ಟ್ ಅನ್ನು ಕನ್ನಡ ಆಡಿಯೋ ಆಗಿ ಪರಿವರ್ತಿಸಿ.",
    "ml-IN": "നമസ്കാരം! ഞാൻ വാണി എഐ ശബ്ദമാണ്. മലയാളത്തിൽ മനോഹരമായ ഓഡിയോ സൃഷ്ടിക്കാം.",
    "ur-IN": "سلام! میں وانی اے آئی کی آواز ہوں۔ آپ اردو میں خوبصورت آڈیو بنا سکتے ہیں۔",
}


def get_preview_text(language_code: str) -> str:
    return PREVIEW_SAMPLES.get(
        language_code,
        "Hello! Welcome to VaniAI, India's AI Voice Generator studio.",
    )


def get_provider_status() -> dict:
    """Report which TTS providers are configured (never exposing secret keys)."""
    return {
        "edge-tts": {
            "name": "Neural Edge TTS (Free)",
            "configured": True,
            "requires_api_key": False,
            "cost": "Free",
            "status": "active",
        },
        "sarvam-ai": {
            "name": "Sarvam AI (Bulbul)",
            "configured": bool(os.getenv("SARVAM_API_KEY")),
            "requires_api_key": True,
            "env_var": "SARVAM_API_KEY",
            "status": "ready" if os.getenv("SARVAM_API_KEY") else "not_configured",
        },
        "ai4bharat": {
            "name": "AI4Bharat Indic-TTS",
            "configured": bool(os.getenv("AI4BHARAT_ENDPOINT_URL")),
            "requires_api_key": False,
            "env_var": "AI4BHARAT_ENDPOINT_URL",
            "status": "ready" if os.getenv("AI4BHARAT_ENDPOINT_URL") else "not_configured",
        },
        "google-cloud-tts": {
            "name": "Google Cloud Text-to-Speech",
            "configured": bool(os.getenv("GOOGLE_TTS_API_KEY")),
            "requires_api_key": True,
            "env_var": "GOOGLE_TTS_API_KEY",
            "status": "ready" if os.getenv("GOOGLE_TTS_API_KEY") else "not_configured",
        },
    }
