"""Every call to Sarvam lives in this file.

chat()           -> sarvam-105b writes text (we ask for JSON)
decide()         -> Sarvam Prism picks between fixed choices, with a probability
speak()          -> Bulbul turns text into speech
transcribe()     -> Saaras turns speech into text
translate()      -> Mayura turns an English question into the student's mixed language
parse_document() -> Document AI turns a document or photo into text
"""
import base64
import io
import json
import os
import re
import time
import wave
import zipfile
from pathlib import Path

import requests
from dotenv import load_dotenv

import limits

load_dotenv(Path(__file__).parent / ".env")

BASE_URL = "https://api.sarvam.ai"
SPEAKER = "aparna_en_edtech"
# The languages a student can mix with English.
LANGUAGES = {
    "te-IN": "Telugu", "hi-IN": "Hindi", "ta-IN": "Tamil", "kn-IN": "Kannada",
    "ml-IN": "Malayalam", "mr-IN": "Marathi", "bn-IN": "Bengali",
}
MAX_TRIES = 3

# Sarvam's prices in rupees, from its pricing page in December 2026.
CHAT_PRICE = (10 / 1_000_000, 25 / 1_000_000)  # each token we send, each token we get
PRISM_PRICE = 4 / 1_000_000  # each token we send
SPEECH_PRICE = 2 / 1_000  # each character spoken
LISTEN_PRICE = 0.49 * 28 / 60  # one answer, counted as the full 28 seconds
PAGE_PRICE = 0.50
TRANSLATE_PRICE = 2 / 1_000  # each character

PARSE_WAIT = 240  # seconds to wait for a document to be read


class SarvamError(Exception):
    """A problem we can explain to the user in plain words."""

    def __init__(self, message, status=502):
        super().__init__(message)
        self.message = message
        self.status = status


REFUSED = "Sarvam could not handle that request. Please try again."
UNHEARD = "I could not hear that recording, so it was not marked. Please record again."
UNREADABLE = "I could not read that file. It may be unclear, damaged or longer than 20 pages."


def _call(method, path, refused=REFUSED, **kwargs):
    """Send one request to Sarvam. Wait and retry only if it is busy.

    refused is what we tell the user if Sarvam does not accept the request.
    """
    if method == "POST":  # only these cost money
        limits.check_budget()
    api_key = os.getenv("SARVAM_API_KEY")
    if not api_key:
        raise SarvamError("The server has no Sarvam API key. Check the .env file.", 500)

    for attempt in range(1, MAX_TRIES + 1):
        try:
            response = requests.request(
                method,
                BASE_URL + path,
                headers={"api-subscription-key": api_key},
                timeout=90,
                **kwargs,
            )
        except requests.RequestException:
            raise SarvamError("Could not reach Sarvam. Check the internet connection.")

        if response.status_code in (200, 201):
            return response.json()
        if response.status_code == 402:
            raise SarvamError("The app has run out of Sarvam credits.", 402)
        if response.status_code in (401, 403):
            raise SarvamError("Sarvam did not accept the API key.", 500)
        if response.status_code in (429, 503):
            if attempt < MAX_TRIES:
                time.sleep(2 * attempt)  # wait 2 seconds, then 4 seconds
                continue
            raise SarvamError("Sarvam is busy. Please wait a minute and try again.", 429)

        # Show the reason in our own terminal, but not to the user.
        print(f"Sarvam error {response.status_code} on {path}: {response.text[:300]}")
        raise SarvamError(refused)


def chat(system, user, schema):
    """Ask sarvam-105b for a reply in the shape of `schema`. Returns a dict.

    Raises ValueError if the reply is not usable JSON.
    """
    reply = _call(
        "POST",
        "/v2/chat/completions",
        json={
            "model": "sarvam-105b",
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.3,
            "max_tokens": 1500,
            "reasoning_effort": None,  # no hidden thinking, so it answers quickly
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "reply", "strict": True, "schema": schema},
            },
        },
    )
    usage = reply.get("usage") or {}
    limits.spend(
        usage.get("prompt_tokens", 0) * CHAT_PRICE[0] + usage.get("completion_tokens", 0) * CHAT_PRICE[1]
    )
    data = json.loads(reply["choices"][0]["message"].get("content") or "")
    if not isinstance(data, dict):
        raise ValueError("The reply was not a JSON object")
    return data


def decide(state, questions):
    """Ask Sarvam Prism multiple-choice questions about `state`.

    Each question is {"instructions": ..., "criteria": {choice: meaning}}.
    Returns, for each question, the probability of every choice.
    """
    reply = _call(
        "POST",
        "/v2/systemone",
        json={
            "model": "sarvam-prism",
            "state": state,
            "questions": {
                str(i): {"type": "choice", **question} for i, question in enumerate(questions)
            },
        },
    )
    limits.spend((reply.get("usage") or {}).get("input_tokens", 0) * PRISM_PRICE)
    return [reply["answers"][str(i)]["probabilities"] for i in range(len(questions))]


def has_indian_letters(text):
    """True if the text has any letters in an Indian script, from Hindi to Malayalam."""
    return re.search(r"[\u0900-\u0d7f]", text) is not None


def speak(text, language):
    """Return WAV audio (bytes) of the text being spoken.

    language is the student's language. Text with only English letters is read as English.
    """
    reply = _call(
        "POST",
        "/text-to-speech",
        json={
            "text": text,
            "language_code": language if has_indian_letters(text) else "en-IN",
            "model": "bulbul:v4-flash",
            "speaker": SPEAKER,
            "output_audio_codec": "wav",
        },
    )
    limits.spend(len(text) * SPEECH_PRICE)
    # Sarvam may send several small WAV files, so join them into one.
    joined = io.BytesIO()
    with wave.open(joined, "wb") as output:
        for number, piece in enumerate(reply["audios"]):
            with wave.open(io.BytesIO(base64.b64decode(piece))) as part:
                if number == 0:
                    output.setparams(part.getparams())
                output.writeframes(part.readframes(part.getnframes()))
    return joined.getvalue()


def transcribe(audio, content_type, keyterms, language):
    """Return the words spoken in the audio, in the student's language mixed with English."""
    form = {"model": "saaras:v4", "mode": "codemix", "language_code": language}
    if keyterms:
        form["keyterms"] = json.dumps(keyterms, ensure_ascii=False)
    reply = _call(
        "POST",
        "/speech-to-text",
        refused=UNHEARD,
        data=form,
        files={"file": ("answer", audio, content_type)},
    )
    limits.spend(LISTEN_PRICE)
    return (reply.get("transcript") or "").strip()


def translate(text, language):
    """Return English text in the student's language, keeping the technical words in English."""
    reply = _call(
        "POST",
        "/translate",
        json={
            "input": text,
            "source_language_code": "en-IN",
            "target_language_code": language,
            "model": "mayura:v1",
            "mode": "code-mixed",
        },
    )
    limits.spend(len(text) * TRANSLATE_PRICE)
    return reply["translated_text"].strip()


def parse_document(file_name, content, content_type, english=True):
    """Return the text of a document or photo as Markdown, and how many pages it had.

    english=False leaves the language out, and then Sarvam reads Indian languages.

    Reading a document is a job: send it, keep asking until it is finished,
    then download a ZIP file that has the text inside.
    """
    form = {"output_format": "md", "content_type": "mixed"}
    if english:
        form["language"] = "en-IN"
    job = _call(
        "POST",
        "/doc-ai/v1/job/parse",
        refused=UNREADABLE,
        data=form,
        files={"file": (file_name, content, content_type)},
    )
    job_path = f"/doc-ai/v1/job/{job['job_id']}"

    give_up_at = time.monotonic() + PARSE_WAIT
    while True:
        reply = _call("GET", job_path + "/status")
        status = reply["status"]
        if status in ("completed", "partially_completed"):
            break
        if status in ("failed", "rejected"):
            raise SarvamError(UNREADABLE + " You can also paste the text.", 422)
        if time.monotonic() > give_up_at:
            raise SarvamError("Reading the file is taking too long. Please try again.", 504)
        time.sleep(2)

    pages = (reply.get("usage") or {}).get("pages_processed") or 1
    limits.spend(pages * PAGE_PRICE)
    link = _call("GET", job_path + "/download-url")["url"]
    try:
        # This link is temporary and already private, so it must not get our key.
        download = requests.get(link, timeout=60)
        download.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
            names = sorted(name for name in archive.namelist() if name.endswith(".md"))
            text = "\n\n".join(archive.read(name).decode("utf-8") for name in names)
            return text.strip(), pages
    except (requests.RequestException, zipfile.BadZipFile):
        raise SarvamError("I could not download the text of that file. Please try again.")
