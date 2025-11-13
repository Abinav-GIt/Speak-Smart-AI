import os, json, sqlite3, random
from datetime import datetime
from flask import Flask, request, jsonify, send_file
from flask_cors import CORS
from pydub import AudioSegment          # 🔹 For audio conversion (webm → wav)
import subprocess
from scoring.engine import PROMPTS
from db.init_db import DB_PATH, init_db as db_init_func
from dotenv import load_dotenv 
import google.generativeai as genai 
from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor
import torch                            # 🔹 Needed for Wav2Vec2
import soundfile as sf                  # 🔹 To read wav files
import difflib
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors
import pandas as pd
import traceback

FFMPEG_PATH = r"C:\ffmpeg-7.1.1-full_build\bin\ffmpeg.exe"
def convert_to_wav(src, dst):
    """Convert any audio to 16kHz mono wav using ffmpeg"""
    cmd = [FFMPEG_PATH, "-y", "-i", src, "-ar", "16000", "-ac", "1", dst]
    subprocess.run(cmd, check=True)
    return dst

# Load model once (not inside score function)
model_name = r"C:\Users\Karkave D\huggingface_models\wav2vec2-large-960h"  # better trained ASR
processor = Wav2Vec2Processor.from_pretrained(model_name)
model = Wav2Vec2ForCTC.from_pretrained(model_name)

# Ensure DB exists
db_init_func()

BASE_DIR = os.path.dirname(__file__)
DATA_DIR = os.path.abspath(os.path.join(BASE_DIR, "..", "data"))
UPLOAD_DIR = os.path.join(DATA_DIR, "uploads")
REPORTS_DIR = os.path.abspath(os.path.join(BASE_DIR, "..", "reports"))

os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(REPORTS_DIR, exist_ok=True)

app = Flask(__name__)
CORS(app)

@app.get("/")
def home():
    return {"message": "SpeakSmart AI Coach Backend running "}

def get_db_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

@app.get("/api/health")
def health():
    return {"status": "ok"}

@app.get("/api/prompts")
def get_prompts():
    try:
        from scoring.engine import PROMPTS
        return PROMPTS   # ✅ return your JSON (from prompts.json)
    except Exception as e:
        return {"error": str(e)}

load_dotenv()

# Get the API key
api_key = os.getenv("GOOGLE_API_KEY")

if not api_key:
    raise ValueError("🚨 No Google API Key found. Please set GOOGLE_API_KEY in .env")
else:
    print("✅ Google API Key loaded successfully")

genai.configure(api_key=api_key)

@app.route("/api/chatbot", methods=["POST"])
def chatbot():
    try:
        data = request.get_json()
        user_msg = data.get("query", "")

        if not user_msg:
            return jsonify({"reply": "⚠️ Please enter a message."})

        # Use Gemini model
        model = genai.GenerativeModel("gemini-2.5-flash")
        response = model.generate_content(user_msg)

        return jsonify({"reply": response.text})
    except Exception as e:
        return jsonify({"reply": f"⚠️ Error: {str(e)}"})

@app.post("/api/register_patient")
def register_patient():
    data = request.json or {}
    name = data.get("name", "Unknown")
    age = int(data.get("age", 0))
    gender = data.get("gender", "")
    language = data.get("language", "")
    conn = get_db_conn()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO patients (name,age,gender,language,created_at) VALUES (?,?,?,?,?)",
        (name, age, gender, language, datetime.utcnow().isoformat()),
    )
    pid = cur.lastrowid
    conn.commit()
    conn.close()
    return {"patient_id": pid, "name": name}

@app.get("/api/patients")
def list_patients():
    conn = get_db_conn()
    cur = conn.cursor()
    cur.execute("SELECT * FROM patients ORDER BY created_at DESC")
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return {"patients": rows}

@app.post("/api/score")
def score_route():
    if "audio" not in request.files:
        return jsonify({"error": "no audio field"}), 400

    try:
        prompt_id = request.form.get("prompt_id", "sun")
        target_text = request.form.get("target_text", "sun")
        patient_id = int(request.form.get("patient_id", 0))
        f = request.files["audio"]

        if f.filename == "":
            return jsonify({"error": "empty filename"}), 400

        # ---- Save uploaded file ----
        ext = f.filename.rsplit(".", 1)[-1].lower() if "." in f.filename else "wav"
        raw_name = f"rec_{prompt_id}_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.{ext}"
        raw_path = os.path.join(UPLOAD_DIR, raw_name)
        f.save(raw_path)

        # ---- Convert to WAV if needed ----
        if ext != "wav":
            wav_name = raw_name.rsplit(".", 1)[0] + ".wav"
            wav_path = os.path.join(UPLOAD_DIR, wav_name)
            convert_to_wav(raw_path, wav_path)
        else:
            wav_path = raw_path

        # ---- Load audio & transcribe ----
        speech, sr = sf.read(wav_path)
        inputs = processor(speech, sampling_rate=sr, return_tensors="pt", padding=True)
        with torch.no_grad():
            logits = model(inputs.input_values).logits
        predicted_ids = torch.argmax(logits, dim=-1)
        transcription = processor.decode(predicted_ids[0]).strip()

        # ---- Compute scores ----
        match = difflib.SequenceMatcher(None, transcription.lower(), target_text.lower()).ratio()
        overall = int(match * 100)
        pronunciation = int(match * 100)
        fluency = random.randint(60, 90)
        prosody = random.randint(60, 90)
        
                # ---- AI Feedback (Gemini 2.5 Flash) ----
        feedback_prompt = f"""
        You are a speech therapist AI. The target word/phrase is "{target_text}".
        The system recognized it as "{transcription}".

        Scores:
        - Overall: {overall}
        - Pronunciation: {pronunciation}
        - Fluency: {fluency}
        - Prosody: {prosody}

        Give 3 short, specific, and encouraging feedback tips to help the user improve.
        """

        model_ai = genai.GenerativeModel("models/gemini-2.5-flash")
        ai_response = model_ai.generate_content(feedback_prompt)
        ai_feedback = ai_response.text.strip() if ai_response and ai_response.text else "Keep practicing clearly and slowly."


        result = {
            "scores": {
                "overall": overall,
                "pronunciation": pronunciation,
                "fluency": fluency,
                "prosody": prosody,
            },
            "advice": [
                f"Target: {target_text}",
                f"Recognized: {transcription}",
                f"Feedback: {ai_feedback}",
                
            ],
        }

        # ---- Save session to database ----
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        cur.execute(
            """INSERT INTO sessions
               (patient_id, prompt_id, prompt_text, raw_file, wav_file,
                overall, pronunciation, fluency, prosody, advice, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                patient_id,
                prompt_id,
                target_text,
                raw_name,
                os.path.basename(wav_path),
                overall,
                pronunciation,
                fluency,
                prosody,
                ai_feedback,
                datetime.utcnow().isoformat(),
            ),
        )
        conn.commit()
        conn.close()

        # ---- Return response ----
        return jsonify(
            {"message": "ok", "result": result, "files": {"raw": raw_name, "wav": os.path.basename(wav_path)}}
        )

    
    except Exception as e:
     print("------ ERROR TRACEBACK ------")
     traceback.print_exc()
     print("------ END TRACEBACK ------")
     return jsonify({
        "error": str(e),
        "result": {
            "scores": {"overall": 0, "pronunciation": 0, "fluency": 0, "prosody": 0},
            "advice": ["Processing failed."]
        }
    }), 500



@app.get("/api/export_excel")
def export_excel():
    conn = sqlite3.connect(DB_PATH)

    # Patients sheet
    patients = pd.read_sql_query("SELECT * FROM patients", conn)

    # Sessions sheet
    sessions = pd.read_sql_query("SELECT * FROM sessions", conn)

    # Combined sheet: JOIN patients + sessions
    combined = pd.read_sql_query("""
        SELECT s.id AS session_id, s.created_at, 
               p.id AS patient_id, p.name, p.age, p.gender, p.language,
               s.prompt_text, s.overall, s.pronunciation, s.fluency, s.prosody, s.advice
        FROM sessions s
        LEFT JOIN patients p ON s.patient_id = p.id
        ORDER BY p.id, s.created_at
    """, conn)

    conn.close()

    # Save to Excel with multiple sheets
    excel_path = os.path.join(REPORTS_DIR, f"export_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.xlsx")
    with pd.ExcelWriter(excel_path, engine="openpyxl") as writer:
        patients.to_excel(writer, sheet_name="Patients", index=False)
        sessions.to_excel(writer, sheet_name="Sessions", index=False)
        combined.to_excel(writer, sheet_name="Patient_Sessions", index=False)

    return send_file(excel_path, as_attachment=True)
        
@app.get("/api/patient/<int:pid>/sessions")
def patient_sessions(pid):
    conn = get_db_conn()
    cur = conn.cursor()
    cur.execute("SELECT * FROM sessions WHERE patient_id=? ORDER BY created_at ASC", (pid,))
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return {"sessions": rows}

from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter

@app.route("/api/patient/<int:patient_id>/report")
def patient_report(patient_id):
    conn = get_db_conn()
    cur = conn.cursor()
    cur.execute("SELECT * FROM patients WHERE id=?", (patient_id,))
    patient = cur.fetchone()
    if not patient:
        return jsonify({"error": "patient not found"}), 404

    cur.execute("SELECT * FROM sessions WHERE patient_id=? ORDER BY created_at ASC", (patient_id,))
    sessions = cur.fetchall()
    conn.close()

    # Ensure reports folder
    os.makedirs(REPORTS_DIR, exist_ok=True)

    report_path = os.path.join(
        REPORTS_DIR,
        f"report_pid_{patient_id}_{datetime.utcnow().strftime('%Y%m%d%H%M%S')}.pdf",
    )

    # Setup PDF
    doc = SimpleDocTemplate(report_path, pagesize=letter)
    styles = getSampleStyleSheet()
    story = []

    # Title
    title_style = ParagraphStyle(
        name="TitleStyle", fontSize=18, leading=22, alignment=1, textColor=colors.darkblue
    )
    story.append(Paragraph("SpeakSmart AI – Progress Report", title_style))
    story.append(Spacer(1, 20))

    # Patient details
    info_style = styles["Normal"]
    story.append(Paragraph(f"<b>Patient:</b> {patient['name']} (ID: {patient_id})", info_style))
    story.append(Paragraph(f"<b>Age:</b> {patient['age']}  &nbsp;&nbsp;  <b>Gender:</b> {patient['gender']}  &nbsp;&nbsp;  <b>Language:</b> {patient['language']}", info_style))
    story.append(Spacer(1, 15))

    # Table for session scores
    if sessions:
        data = [["Session", "Date", "Prompt", "Overall", "Pronunciation", "Fluency", "Prosody", "Advice"]]
        for s in sessions:
            data.append([
                s["id"],
                s["created_at"],
                s["prompt_text"],
                s["overall"],
                s["pronunciation"],
                s["fluency"],
                s["prosody"],
                (s["advice"][:40] + "...") if s["advice"] and len(s["advice"]) > 40 else (s["advice"] or "-")
            ])

        table = Table(
    data,
    repeatRows=1,
    colWidths=[50, 120, 80, 60, 90, 70, 70, 170]  # Adjusted for better balance
)

        table.setStyle(TableStyle([
    # Header styling
    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#4B9CD3")),  # pleasant blue
    ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
    ("ALIGN", (0, 0), (-1, 0), "CENTER"),
    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
    ("FONTSIZE", (0, 0), (-1, 0), 11),
    ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
    ("TOPPADDING", (0, 0), (-1, 0), 8),

    # Body styling
    ("BACKGROUND", (0, 1), (-1, -1), colors.whitesmoke),
    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.beige, colors.whitesmoke]),
    ("TEXTCOLOR", (0, 1), (-1, -1), colors.black),
    ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
    ("FONTSIZE", (0, 1), (-1, -1), 10),
    ("ALIGN", (0, 1), (-2, -1), "CENTER"),  # center numeric columns
    ("ALIGN", (-1, 1), (-1, -1), "LEFT"),  # left align advice text

    # Padding
    ("LEFTPADDING", (0, 0), (-1, -1), 6),
    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ("TOPPADDING", (0, 0), (-1, -1), 5),
    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),

    # Borders
    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
    ("BOX", (0, 0), (-1, -1), 1, colors.black),
]))
        story.append(table)
    else:
        story.append(Paragraph("⚠️ No sessions recorded for this patient yet.", styles["Italic"]))

    # Build PDF
    doc.build(story)

    return send_file(report_path, as_attachment=True)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5001, debug=True)
