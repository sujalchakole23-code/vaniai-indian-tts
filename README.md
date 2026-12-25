# VaniAI (वाणी AI) — Indian AI Voice Generator Studio

Free-mode Indian AI Text-to-Speech platform with real neural voices for 10 Indian languages (Hindi, Marathi, Indian English, Tamil, Telugu, Bengali, Gujarati, Kannada, Malayalam, Urdu).

## Quick Start (Mac / Linux)

```bash
cd indian-ai-tts
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cd backend
uvicorn main:app --host 127.0.0.1 --port 8000
```

Then open **http://127.0.0.1:8000** in your browser.

## Default Admin Login
- **Email:** `admin@vaniai.in`
- **Password:** `VaniAdmin@2026`

## Features
- 100% Free Mode (no payment gateway or API keys required out of the box)
- 3 free audio generations per new registered user (persisted in SQLite backend)
- Real MP3 generation & preview with speed/pitch controls
- Audio history & MP3 download
- Admin panel for users, voices, languages, logs & future inactive plans (₹49 / ₹99 / ₹149)
