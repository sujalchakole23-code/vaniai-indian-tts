import json
import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import pbkdf2_hmac
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
AUDIO_DIR = BASE_DIR / "audio"
DB_PATH = DATA_DIR / "vaniai.db"

DATA_DIR.mkdir(parents=True, exist_ok=True)
AUDIO_DIR.mkdir(parents=True, exist_ok=True)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def hash_password(password: str, salt: str | None = None) -> str:
    if salt is None:
        salt = secrets.token_hex(16)
    dk = pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"{salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt, hex_hash = stored_hash.split("$", 1)
    except ValueError:
        return False
    check = hash_password(password, salt)
    return secrets.compare_digest(check, stored_hash)


@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# Verified Indian neural voices supported by free edge-tts (no API key needed)
SEED_LANGUAGES = [
    ("hi-IN", "Hindi", "हिन्दी", 1),
    ("mr-IN", "Marathi", "मराठी", 1),
    ("en-IN", "English (India)", "Indian English", 1),
    ("ta-IN", "Tamil", "தமிழ்", 1),
    ("te-IN", "Telugu", "తెలుగు", 1),
    ("bn-IN", "Bengali", "বাংলা", 1),
    ("gu-IN", "Gujarati", "ગુજરાતી", 1),
    ("kn-IN", "Kannada", "ಕನ್ನಡ", 1),
    ("ml-IN", "Malayalam", "മലയാളം", 1),
    ("ur-IN", "Urdu (India)", "اردو", 1),
]

SEED_VOICES = [
    # Hindi
    ("hi-IN-SwaraNeural", "Swara", "hi-IN-SwaraNeural", "Hindi", "hi-IN", "Female", "Warm & Storytelling", "Young Adult", "edge-tts", 1),
    ("hi-IN-MadhurNeural", "Madhur", "hi-IN-MadhurNeural", "Hindi", "hi-IN", "Male", "Professional Narration", "Adult", "edge-tts", 1),
    # Marathi
    ("mr-IN-AarohiNeural", "Aarohi", "mr-IN-AarohiNeural", "Marathi", "mr-IN", "Female", "Natural Conversational", "Young Adult", "edge-tts", 1),
    ("mr-IN-ManoharNeural", "Manohar", "mr-IN-ManoharNeural", "Marathi", "mr-IN", "Male", "Clear Narration", "Adult", "edge-tts", 1),
    # Indian English
    ("en-IN-NeerjaNeural", "Neerja", "en-IN-NeerjaNeural", "English (India)", "en-IN", "Female", "Expressive & Modern", "Young Adult", "edge-tts", 1),
    ("en-IN-PrabhatNeural", "Prabhat", "en-IN-PrabhatNeural", "English (India)", "en-IN", "Male", "Professional & Calm", "Adult", "edge-tts", 1),
    # Tamil
    ("ta-IN-PallaviNeural", "Pallavi", "ta-IN-PallaviNeural", "Tamil", "ta-IN", "Female", "Natural Conversational", "Young Adult", "edge-tts", 1),
    ("ta-IN-ValluvarNeural", "Valluvar", "ta-IN-ValluvarNeural", "Tamil", "ta-IN", "Male", "Storytelling & News", "Mature", "edge-tts", 1),
    # Telugu
    ("te-IN-ShrutiNeural", "Shruti", "te-IN-ShrutiNeural", "Telugu", "te-IN", "Female", "Natural & Friendly", "Young Adult", "edge-tts", 1),
    ("te-IN-MohanNeural", "Mohan", "te-IN-MohanNeural", "Telugu", "te-IN", "Male", "Clear Narration", "Adult", "edge-tts", 1),
    # Bengali
    ("bn-IN-TanishaaNeural", "Tanishaa", "bn-IN-TanishaaNeural", "Bengali", "bn-IN", "Female", "Soft & Storytelling", "Young Adult", "edge-tts", 1),
    ("bn-IN-BashkarNeural", "Bashkar", "bn-IN-BashkarNeural", "Bengali", "bn-IN", "Male", "Professional Narration", "Adult", "edge-tts", 1),
    # Gujarati
    ("gu-IN-DhwaniNeural", "Dhwani", "gu-IN-DhwaniNeural", "Gujarati", "gu-IN", "Female", "Clear & Friendly", "Young Adult", "edge-tts", 1),
    ("gu-IN-NiranjanNeural", "Niranjan", "gu-IN-NiranjanNeural", "Gujarati", "gu-IN", "Male", "Warm Narration", "Adult", "edge-tts", 1),
    # Kannada
    ("kn-IN-SapnaNeural", "Sapna", "kn-IN-SapnaNeural", "Kannada", "kn-IN", "Female", "Natural Conversational", "Young Adult", "edge-tts", 1),
    ("kn-IN-GaganNeural", "Gagan", "kn-IN-GaganNeural", "Kannada", "kn-IN", "Male", "Clear Narration", "Adult", "edge-tts", 1),
    # Malayalam
    ("ml-IN-SobhanaNeural", "Sobhana", "ml-IN-SobhanaNeural", "Malayalam", "ml-IN", "Female", "Warm & Clear", "Adult", "edge-tts", 1),
    ("ml-IN-MidhunNeural", "Midhun", "ml-IN-MidhunNeural", "Malayalam", "ml-IN", "Male", "Professional Narration", "Adult", "edge-tts", 1),
    # Urdu (India)
    ("ur-IN-GulNeural", "Gul", "ur-IN-GulNeural", "Urdu (India)", "ur-IN", "Female", "Poetic & Expressive", "Young Adult", "edge-tts", 1),
    ("ur-IN-SalmanNeural", "Salman", "ur-IN-SalmanNeural", "Urdu (India)", "ur-IN", "Male", "Warm Storytelling", "Mature", "edge-tts", 1),
]

SEED_PLANS = [
    (
        "basic",
        "BASIC",
        49,
        "monthly",
        json.dumps([
            "Normal Text-to-Speech (all standard Indian voices)",
            "Unlimited duration audio generation for 1 month",
            "MP3 audio downloads",
        ]),
        0,  # Inactive in FREE MODE
    ),
    (
        "advanced",
        "ADVANCED",
        99,
        "monthly",
        json.dumps([
            "Everything in Basic (₹49)",
            "Personal Voice Cloning (consent-verified)",
            "Use cloned voice in Text-to-Speech",
            "Larger voice library & advanced controls",
        ]),
        0,  # Inactive in FREE MODE
    ),
    (
        "premium",
        "PREMIUM",
        149,
        "monthly",
        json.dumps([
            "Everything in Advanced (₹99)",
            "Multiple speaker dialogue",
            "Premium voices & priority generation",
            "Higher usage limits",
        ]),
        0,  # Inactive in FREE MODE
    ),
]


def init_db() -> None:
    with get_db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                auth_provider TEXT NOT NULL DEFAULT 'email',
                role TEXT NOT NULL DEFAULT 'user',
                free_credits INTEGER NOT NULL DEFAULT 3,
                max_free_credits INTEGER NOT NULL DEFAULT 3,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS password_resets (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                expires_at TEXT NOT NULL,
                used INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS languages (
                code TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                native_name TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS voices (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                short_name TEXT NOT NULL,
                language TEXT NOT NULL,
                language_code TEXT NOT NULL,
                gender TEXT NOT NULL,
                style TEXT NOT NULL,
                age_group TEXT NOT NULL,
                provider TEXT NOT NULL DEFAULT 'edge-tts',
                enabled INTEGER NOT NULL DEFAULT 1,
                FOREIGN KEY (language_code) REFERENCES languages(code)
            );

            CREATE TABLE IF NOT EXISTS audio_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                text TEXT NOT NULL,
                language_code TEXT NOT NULL,
                language_name TEXT NOT NULL,
                voice_id TEXT NOT NULL,
                voice_name TEXT NOT NULL,
                speed REAL NOT NULL DEFAULT 1.0,
                pitch INTEGER NOT NULL DEFAULT 0,
                style TEXT NOT NULL DEFAULT 'neutral',
                duration_seconds REAL NOT NULL DEFAULT 0.0,
                file_path TEXT NOT NULL,
                file_size INTEGER NOT NULL DEFAULT 0,
                provider TEXT NOT NULL DEFAULT 'edge-tts',
                status TEXT NOT NULL DEFAULT 'completed',
                error_message TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS subscription_plans (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                price_inr INTEGER NOT NULL,
                billing_cycle TEXT NOT NULL DEFAULT 'monthly',
                features_json TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS system_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS api_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                provider TEXT NOT NULL,
                action TEXT NOT NULL,
                status TEXT NOT NULL,
                error_message TEXT,
                chars_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            """
        )

        # Seed languages
        conn.executemany(
            "INSERT OR IGNORE INTO languages (code, name, native_name, enabled) VALUES (?, ?, ?, ?)",
            SEED_LANGUAGES,
        )

        # Seed voices
        conn.executemany(
            """INSERT OR IGNORE INTO voices
            (id, name, short_name, language, language_code, gender, style, age_group, provider, enabled)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            SEED_VOICES,
        )

        # Seed future subscription plans (inactive in FREE MODE)
        conn.executemany(
            """INSERT OR IGNORE INTO subscription_plans
            (id, name, price_inr, billing_cycle, features_json, active)
            VALUES (?, ?, ?, ?, ?, ?)""",
            SEED_PLANS,
        )

        # Seed default system settings
        default_settings = [
            ("free_mode", "true"),
            ("payments_enabled", "false"),
            ("voice_cloning_enabled", "false"),
            ("default_free_credits", "3"),
            ("max_free_duration_seconds", "60"),
            ("max_free_chars", "900"),
            ("primary_tts_provider", "edge-tts"),
        ]
        conn.executemany(
            "INSERT OR IGNORE INTO system_settings (key, value) VALUES (?, ?)",
            default_settings,
        )

        # Seed default admin account if none exists
        admin_email = os.getenv("ADMIN_EMAIL", "admin@vaniai.in").lower()
        admin_password = os.getenv("ADMIN_PASSWORD", "VaniAdmin@2026")
        existing = conn.execute("SELECT id FROM users WHERE email = ?", (admin_email,)).fetchone()
        if not existing:
            conn.execute(
                """INSERT INTO users (email, name, password_hash, auth_provider, role, free_credits, max_free_credits, is_active, created_at)
                VALUES (?, ?, ?, 'email', 'admin', 100, 100, 1, ?)""",
                (admin_email, "SUJAL CHAKOLE", hash_password(admin_password), utc_now_iso()),
            )
