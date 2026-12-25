"""The web server.

Run it with:  python -m uvicorn main:app
Then open:    http://localhost:8000
"""
import base64
import json
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse

import examiner
import notes_file
import sarvam_client
from sarvam_client import SarvamError

PAGE = Path(__file__).parent / "static" / "index.html"
SAMPLE = Path(__file__).parent / "sample" / "viva.json"  # made by make_sample.py
QUESTIONS = 6
PRACTICE_QUESTIONS = 2  # for each weak topic
MAX_NOTES = 60_000  # characters, about 20 full pages
MAX_AUDIO = 5_000_000  # bytes, far more than 28 seconds needs
MAX_TYPED = 1_000  # characters
MAX_SESSIONS = 100

app = FastAPI()

# One session is one viva (all lost when the server restarts):
#   notes, topics
#   current: the question on screen, and its mark once it is answered
#   history: the finished questions, with their topic, action and score
#   total: how many questions this viva has
#   asked_before: questions from an earlier round, so practice does not repeat them
#   finished: every question of a completed viva, kept for the report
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


def get_session(session_id):
    session = sessions.get(session_id)
    if session is None:
        raise HTTPException(404, "This session has ended. Please start a new viva.")
    return session


def read_answer(audio, text, session):
    """Return the student's words, from a recording or from the typing box."""
    if audio is None:
        text = text.strip()
        if not any(character.isalnum() for character in text):
            raise HTTPException(400, "Please record or type an answer first.")
        if len(text) > MAX_TYPED:
            raise HTTPException(400, "That answer is too long. Please make it shorter.")
        return text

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


def ask_next(notes, topics, history, asked_before):
    """Choose and write the next question."""
    action, topic = examiner.plan_next(history, len(topics))
    question = examiner.make_question(
        notes,
        topics[topic]["lines"],
        action,
        missed=history[-1]["missed_points"] if action == "followup" else (),
        asked=asked_before + [turn["question"] for turn in history],
    )
    return {**question, "topic": topic, "action": action, "mark": None}


def question_for_page(session):
    current = session["current"]
    return {
        "number": len(session["history"]) + 1,
        "total": session["total"],
        "topic": session["topics"][current["topic"]]["name"],
        "action": current["action"],
        "question": current["question"],
        # The sample viva comes with its first question already spoken.
        "audio": current.get("audio") or speak_or_none(current["question"]),
    }


def open_session(notes, topics, total, asked_before, first=None):
    """Start a viva and return what the page needs to show it.

    first is a ready-made first question. Without it, we ask the AI for one.
    """
    session = {
        "notes": notes,
        "topics": topics,
        "current": first or ask_next(notes, topics, [], asked_before),
        "history": [],
        "total": total,
        "asked_before": asked_before,
        "finished": None,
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


# ---- What the page can ask for ----

@app.get("/")
def home():
    return FileResponse(PAGE)


@app.post("/api/start")
def start_viva(notes: str = Form(""), file: UploadFile | None = File(None)):
    is_file = file is not None and bool(file.filename)
    if is_file:
        notes = notes_file.read_notes(file.filename, file.file.read(notes_file.MAX_FILE + 1))
    # Windows uses different line endings. Use plain ones everywhere.
    notes = notes.replace("\r\n", "\n").strip()
    if len(notes) < 40:
        if is_file:
            raise HTTPException(422, "I could not read enough text. Try a clearer photo, paste your notes, or try the sample notes.")
        raise HTTPException(400, "Please paste a few lines of notes, or choose a file.")
    was_cut = is_file and len(notes) > MAX_NOTES
    if was_cut:
        notes = notes[:MAX_NOTES]
    if len(notes) > MAX_NOTES:
        raise HTTPException(400, "These notes are too long. Please paste a shorter part.")

    return {**open_session(notes, examiner.find_topics(notes), QUESTIONS, []), "was_cut": was_cut}


@app.post("/api/sample")
def start_sample():
    """Start a viva on the sample notes. This is all saved, so it costs nothing."""
    sample = json.loads(SAMPLE.read_text(encoding="utf-8"))
    return open_session(sample["notes"], sample["topics"], QUESTIONS, [], sample["first"])


@app.post("/api/practise-weak")
def practise_weak_topics(session_id: str = Form(...)):
    """Start a short new viva on only the weakest topics of a finished one."""
    old = get_session(session_id)
    if old["finished"] is None:
        raise HTTPException(400, "Please finish this viva first.")
    weakest = examiner.make_report(old["topics"], old["finished"])["weakest"]
    if not weakest:
        raise HTTPException(400, "You have no weak topics to practise.")
    topics = [old["topics"][number] for number in weakest]
    asked = old["asked_before"] + [turn["question"] for turn in old["finished"]]
    return open_session(old["notes"], topics, PRACTICE_QUESTIONS * len(topics), asked)


@app.post("/api/answer")
def answer_question(
    session_id: str = Form(...), audio: UploadFile | None = File(None), text: str = Form("")
):
    """Mark a spoken or typed answer. Answering again replaces the mark."""
    session = get_session(session_id)
    current = session["current"]
    transcript = read_answer(audio, text, session)
    mark = examiner.mark_answer(
        session["notes"], current["question"], current["needed_points"], transcript
    )
    current["mark"] = mark
    return {
        "transcript": transcript,
        **mark,
        "feedback_audio": speak_or_none(mark["spoken_feedback"]),
        "last_question": len(session["history"]) + 1 >= session["total"],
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
    if len(history) >= session["total"]:
        session["finished"] = history
        return {"done": True, "report": examiner.make_report(session["topics"], history)}

    # Save only after the new question is ready, so a failure loses nothing.
    new_question = ask_next(session["notes"], session["topics"], history, session["asked_before"])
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
    transcript = read_answer(audio, "", session)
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
