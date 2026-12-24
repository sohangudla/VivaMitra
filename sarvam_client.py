"""Every call to Sarvam lives in this file.

chat()       -> sarvam-105b writes text (we ask for JSON)
speak()      -> Bulbul turns text into speech
transcribe() -> Saaras turns speech into text
"""
import base64
import io
import json
import os
import time
import wave
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

BASE_URL = "https://api.sarvam.ai"
SPEAKER = "simran_en_customer"
MAX_TRIES = 3


class SarvamError(Exception):
    """A problem we can explain to the user in plain words."""

    def __init__(self, message, status=502):
        super().__init__(message)
        self.message = message
        self.status = status


def _post(path, **kwargs):
    """Send one request to Sarvam. Wait and retry only if it is busy."""
    api_key = os.getenv("SARVAM_API_KEY")
    if not api_key:
        raise SarvamError("The server has no Sarvam API key. Check the .env file.", 500)

    for attempt in range(1, MAX_TRIES + 1):
        try:
            response = requests.post(
                BASE_URL + path,
                headers={"api-subscription-key": api_key},
                timeout=90,
                **kwargs,
            )
        except requests.RequestException:
            raise SarvamError("Could not reach Sarvam. Check the internet connection.")

        if response.status_code == 200:
            return response.json()
        if response.status_code == 402:
            raise SarvamError("The app has run out of Sarvam credits.", 402)
        if response.status_code == 403:
            raise SarvamError("Sarvam did not accept the API key.", 500)
        if response.status_code in (429, 503):
            if attempt < MAX_TRIES:
                time.sleep(2 * attempt)  # wait 2 seconds, then 4 seconds
                continue
            raise SarvamError("Sarvam is busy. Please wait a minute and try again.", 429)

        # Show the reason in our own terminal, but not to the user.
        print(f"Sarvam error {response.status_code} on {path}: {response.text[:300]}")
        raise SarvamError("Sarvam could not handle that request. Please try again.")


def chat(system, user, schema=None):
    """Ask sarvam-105b for a JSON reply and return it as a dict.

    With a schema, it answers quickly in that exact shape, without thinking.
    Without one, it thinks first: slower, but much more careful at marking.
    Raises ValueError if the reply is not usable JSON.
    """
    request = {
        "model": "sarvam-105b",
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0.3,
    }
    if schema:
        request["max_tokens"] = 1500
        request["reasoning_effort"] = None
        request["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": "reply", "strict": True, "schema": schema},
        }
    else:
        request["max_tokens"] = 12000  # the hidden thinking counts here too
        request["reasoning_effort"] = "low"

    reply = _post("/v2/chat/completions", json=request)
    content = reply["choices"][0]["message"].get("content") or ""
    # Keep only the part from the first { to the last }, in case of extra text.
    data = json.loads(content[content.find("{"):content.rfind("}") + 1])
    if not isinstance(data, dict):
        raise ValueError("The reply was not a JSON object")
    return data


def speak(text):
    """Return WAV audio (bytes) of the text being spoken."""
    reply = _post(
        "/text-to-speech",
        json={
            "text": text,
            "language_code": "en-IN",
            "model": "bulbul:v4-flash",
            "speaker": SPEAKER,
            "output_audio_codec": "wav",
        },
    )
    # Sarvam may send several small WAV files, so join them into one.
    joined = io.BytesIO()
    with wave.open(joined, "wb") as output:
        for number, piece in enumerate(reply["audios"]):
            with wave.open(io.BytesIO(base64.b64decode(piece))) as part:
                if number == 0:
                    output.setparams(part.getparams())
                output.writeframes(part.readframes(part.getnframes()))
    return joined.getvalue()


def transcribe(audio, content_type, keyterms):
    """Return the words spoken in the audio, in mixed English and Telugu."""
    form = {"model": "saaras:v4", "mode": "codemix"}
    if keyterms:
        form["keyterms"] = json.dumps(keyterms, ensure_ascii=False)
    reply = _post(
        "/speech-to-text",
        data=form,
        files={"file": ("answer", audio, content_type)},
    )
    return (reply.get("transcript") or "").strip()
