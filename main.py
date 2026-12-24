"""The web server.

Run it with:  python -m uvicorn main:app
Then open:    http://localhost:8000
"""
import base64
import io
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pypdf import PdfReader

import examiner
import sarvam_client
from sarvam_client import SarvamError

PAGE = Path(__file__).parent / "static" / "index.html"
QUESTIONS = 6
MAX_NOTES = 20_000  # characters
MAX_PAGES = 5
MAX_FILE = 10_000_000  # bytes
MAX_AUDIO = 5_000_000  # bytes, far more than 28 seconds needs
MAX_SESSIONS = 100

app = FastAPI()

# One session is one viva (all lost when the server restarts):
#   notes, topics
#   current: the question on screen, and its mark once it is answered
#   history: the finished questions, with their topic, action and score
sessions = {}


@app.exception_handler(SarvamError)
def show_sarvam_error(request, error):
    return JSONResponse({"detail": error.message}, status_code=error.status)


# ---- Helpers ----

def speak_or_none(text):
    """Return speech for the page. If only the voice fails, the text still shows."""
    try:
        return base64.b64encode(sarvam_client.speak(text)).decode()
    except SarvamError as error:
        print("Could not speak:", error.message)
        return None


def read_upload(file):
    """Check an uploaded PDF or photo, then return its text."""
    content = file.file.read(MAX_FILE + 1)
    if len(content) > MAX_FILE:
        raise HTTPException(400, "That file is too big. The limit is 10 MB.")

    # Look at the first bytes, because a file name can be wrong.
    if content.startswith(b"%PDF"):
        name, content_type = "notes.pdf", "application/pdf"
        try:
            pages = len(PdfReader(io.BytesIO(content)).pages)
        except Exception:  # pypdf raises many kinds of error for damaged files
            raise HTTPException(400, "I could not open that PDF. It may be damaged or locked.")
        if pages > MAX_PAGES:
            raise HTTPException(400, f"That PDF has {pages} pages. The limit is {MAX_PAGES}.")
    elif content.startswith(b"\x89PNG"):
        name, content_type = "notes.png", "image/png"
    elif content.startswith(b"\xff\xd8\xff"):
        name, content_type = "notes.jpg", "image/jpeg"
    else:
        raise HTTPException(400, "Please upload a PDF, PNG or JPG file.")

    text = sarvam_client.parse_document(name, content, content_type)
    if len(text) < 40:
        raise HTTPException(422, "I could not read enough text. Try a clearer photo, or paste your notes.")
    return text[:MAX_NOTES]


def get_session(session_id):
    session = sessions.get(session_id)
    if session is None:
        raise HTTPException(404, "This session has ended. Please start a new viva.")
    return session


def hear(audio, session):
    """Check a recording and return the words in it."""
    recording = audio.file.read(MAX_AUDIO + 1)
    if not recording:
        raise HTTPException(400, "The recording was empty. Please record again.")
    if len(recording) > MAX_AUDIO:
        raise HTTPException(400, "The recording is too long. Please keep it under 28 seconds.")
    # Browsers send "audio/webm;codecs=opus". Sarvam only needs the first part.
    content_type = (audio.content_type or "audio/webm").split(";")[0]
    transcript = sarvam_client.transcribe(recording, content_type, session["current"]["keyterms"])
    if not any(character.isalnum() for character in transcript):
        raise HTTPException(400, "I could not hear an answer, so it was not marked. Please record again.")
    return transcript


def ask_next(notes, topics, history):
    """Choose and write the next question."""
    action, topic = examiner.plan_next(history, len(topics))
    question = examiner.make_question(
        notes,
        topics[topic]["lines"],
        action,
        missed=history[-1]["missed_points"] if action == "followup" else (),
        asked=[turn["question"] for turn in history],
    )
    return {**question, "topic": topic, "action": action, "mark": None}


def question_for_page(session):
    current = session["current"]
    return {
        "number": len(session["history"]) + 1,
        "total": QUESTIONS,
        "topic": session["topics"][current["topic"]]["name"],
        "action": current["action"],
        "question": current["question"],
        "audio": speak_or_none(current["question"]),
    }


# ---- What the page can ask for ----

@app.get("/")
def home():
    return FileResponse(PAGE)


@app.post("/api/start")
def start_viva(notes: str = Form(""), file: UploadFile | None = File(None)):
    if file is not None and file.filename:
        notes = read_upload(file)
    # Browsers send Windows line endings. Use plain ones everywhere.
    notes = notes.replace("\r\n", "\n").strip()
    if len(notes) < 40:
        raise HTTPException(400, "Please paste a few lines of notes, or choose a file.")
    if len(notes) > MAX_NOTES:
        raise HTTPException(400, "These notes are too long. Please paste a shorter part.")

    topics = examiner.find_topics(notes)
    session = {
        "notes": notes,
        "topics": topics,
        "current": ask_next(notes, topics, []),
        "history": [],
    }
    if len(sessions) >= MAX_SESSIONS:
        sessions.pop(next(iter(sessions)))  # forget the oldest session
    session_id = uuid.uuid4().hex
    sessions[session_id] = session
    return {
        "session_id": session_id,
        "notes": notes,
        "topics": [topic["name"] for topic in topics],
        **question_for_page(session),
    }


@app.post("/api/answer")
def answer_question(session_id: str = Form(...), audio: UploadFile = File(...)):
    """Mark an answer. Recording again replaces the mark for this question."""
    session = get_session(session_id)
    current = session["current"]
    transcript = hear(audio, session)
    mark = examiner.mark_answer(
        session["notes"], current["question"], current["needed_points"], transcript
    )
    current["mark"] = mark
    return {
        "transcript": transcript,
        **mark,
        "feedback_audio": speak_or_none(mark["spoken_feedback"]),
        "last_question": len(session["history"]) + 1 >= QUESTIONS,
    }


@app.post("/api/next")
def next_question(session_id: str = Form(...)):
    session = get_session(session_id)
    current = session["current"]
    if current["mark"] is None:
        raise HTTPException(400, "Please answer this question first.")
    turn = {
        "topic": current["topic"],
        "action": current["action"],
        "question": current["question"],
        "score": current["mark"]["score"],
        "missed_points": current["mark"]["missed_points"] + current["mark"]["unsure_points"],
    }
    history = session["history"] + [turn]
    if len(history) >= QUESTIONS:
        return {"done": True, "scores": [turn["score"] for turn in history]}

    # Save only after the new question is ready, so a failure loses nothing.
    new_question = ask_next(session["notes"], session["topics"], history)
    session["history"], session["current"] = history, new_question
    return {"done": False, **question_for_page(session)}


@app.post("/api/say-english")
def say_english(session_id: str = Form(...)):
    """Speak the clear English answer. Only made when the student asks for it."""
    mark = get_session(session_id)["current"]["mark"]
    text = " ".join(part for part in (mark["interview_answer"], mark["added_point"]) if part) if mark else ""
    if not text:
        raise HTTPException(400, "There is no English answer to say yet.")
    if "english_audio" not in mark:
        mark["english_audio"] = base64.b64encode(sarvam_client.speak(text)).decode()
    return {"audio": mark["english_audio"]}


@app.post("/api/practice")
def practise(session_id: str = Form(...), audio: UploadFile = File(...)):
    """Check which points a practice attempt covers. It never changes the score."""
    session = get_session(session_id)
    current = session["current"]
    if current["mark"] is None:
        raise HTTPException(400, "Please answer the question first.")
    transcript = hear(audio, session)
    after = examiner.check_points(current["question"], current["needed_points"], transcript)
    return {
        "transcript": transcript,
        "points": [
            {
                "text": point,
                "before": point in current["mark"]["correct_points"],
                "after": result == "right",
            }
            for point, result in zip(current["needed_points"], after)
        ],
    }
