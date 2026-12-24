"""The web server.

Run it with:  python -m uvicorn main:app --reload
Then open:    http://localhost:8000
"""
import base64
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse

import examiner
import sarvam_client
from sarvam_client import SarvamError

PAGE = Path(__file__).parent / "static" / "index.html"
MAX_NOTES = 20_000  # characters
MAX_AUDIO = 5_000_000  # bytes, far more than 28 seconds needs
MAX_SESSIONS = 100

app = FastAPI()
sessions = {}  # session id -> notes, question, needed points, keyterms (lost on restart)


@app.exception_handler(SarvamError)
def show_sarvam_error(request, error):
    return JSONResponse({"detail": error.message}, status_code=error.status)


@app.get("/")
def home():
    return FileResponse(PAGE)


@app.post("/api/question")
def ask_question(notes: str = Form("")):
    notes = notes.strip()
    if len(notes) < 40:
        raise HTTPException(400, "Please paste at least a few lines of notes.")
    if len(notes) > MAX_NOTES:
        raise HTTPException(400, "These notes are too long. Please paste a shorter part.")

    question, needed_points, keyterms = examiner.make_question(notes)

    # If only the voice fails, the student can still read the question.
    try:
        audio = base64.b64encode(sarvam_client.speak(question)).decode()
    except SarvamError as error:
        print("Could not speak the question:", error.message)
        audio = None

    if len(sessions) >= MAX_SESSIONS:
        sessions.pop(next(iter(sessions)))  # forget the oldest session
    session_id = uuid.uuid4().hex
    sessions[session_id] = {
        "notes": notes,
        "question": question,
        "needed_points": needed_points,
        "keyterms": keyterms,
    }
    return {"session_id": session_id, "question": question, "audio": audio}


@app.post("/api/answer")
def answer_question(session_id: str = Form(...), audio: UploadFile = File(...)):
    session = sessions.get(session_id)
    if session is None:
        raise HTTPException(404, "This session has ended. Please ask for a new question.")

    recording = audio.file.read(MAX_AUDIO + 1)
    if not recording:
        raise HTTPException(400, "The recording was empty. Please record again.")
    if len(recording) > MAX_AUDIO:
        raise HTTPException(400, "The recording is too long. Please keep it under 28 seconds.")

    # Browsers send "audio/webm;codecs=opus". Sarvam only needs the first part.
    content_type = (audio.content_type or "audio/webm").split(";")[0]
    transcript = sarvam_client.transcribe(recording, content_type, session["keyterms"])
    if not any(character.isalnum() for character in transcript):
        raise HTTPException(400, "I could not hear an answer, so it was not marked. Please record again.")

    result = examiner.mark_answer(
        session["notes"], session["question"], session["needed_points"], transcript
    )
    return {"transcript": transcript, **result}
