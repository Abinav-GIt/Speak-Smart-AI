
# SpeakSmart AI Coach – Full Prototype (with DB & PDF reports)

This prototype includes:
- Flask backend with SQLite storage for patients & sessions.
- Scoring engine (lightweight embedding + fluency/prosody proxies).
- PDF progress report generation (reportlab).
- Attractive frontend (record, score, track, download report).

## How to run
1. Backend:
   cd backend
   python -m venv .venv
   # activate .venv (Windows/macOS/Linux)
   pip install -r requirements.txt
   # install ffmpeg on your system
   python app.py  # runs on http://127.0.0.1:5002
2. Frontend:
   open frontend/index.html or run a simple server:
   cd frontend
   python -m http.server 8080
   visit http://127.0.0.1:8080

## Replace placeholders
- Replace placeholder reference audio in `data/references/<prompt_id>/ref1.wav` with real therapist recordings (16k mono WAV recommended) for meaningful pronunciation scores.

## Notes
- This is an educational prototype; not a clinical diagnostic tool.
- Ensure `ffmpeg` is installed so audio conversion works.
