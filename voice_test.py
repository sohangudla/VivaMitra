"""Voice test: transcribe myvoice.wav twice, without and with keyterms.

Run it with:  python voice_test.py
"""
import json
import os
import sys
import wave
from pathlib import Path

import requests
from dotenv import load_dotenv

FOLDER = Path(__file__).parent
AUDIO_FILE = FOLDER / "myvoice.wav"
URL = "https://api.sarvam.ai/speech-to-text"
KEYTERMS = ["setup time", "hold time", "clock edge", "flip-flop", "metastability"]

# Transcripts can contain Telugu letters, so make sure Windows can print them.
sys.stdout.reconfigure(encoding="utf-8")


def transcribe(api_key, keyterms=None):
    """Send the recording to Sarvam and return the transcript text."""
    form = {"model": "saaras:v4", "mode": "codemix"}
    if keyterms:
        # Sarvam wants the list as one JSON string, not as repeated fields.
        form["keyterms"] = json.dumps(keyterms)

    with open(AUDIO_FILE, "rb") as audio:
        response = requests.post(
            URL,
            headers={"api-subscription-key": api_key},
            data=form,
            files={"file": ("myvoice.wav", audio, "audio/wav")},
            timeout=60,
        )

    if response.status_code != 200:
        sys.exit(f"Sarvam returned error {response.status_code}: {response.text}")
    return response.json()["transcript"]


def main():
    load_dotenv(FOLDER / ".env")
    api_key = os.getenv("SARVAM_API_KEY")
    if not api_key:
        sys.exit("SARVAM_API_KEY not found. Is there a .env file in this folder?")
    if not AUDIO_FILE.exists():
        sys.exit("myvoice.wav not found in this folder.")

    # Sarvam's normal endpoint rejects audio longer than 30 seconds.
    try:
        with wave.open(str(AUDIO_FILE)) as wav:
            seconds = wav.getnframes() / wav.getframerate()
    except (wave.Error, EOFError) as error:
        sys.exit(f"myvoice.wav is not a normal WAV file ({error}).")
    print(f"Recording length: {seconds:.1f} seconds")
    if seconds > 30:
        sys.exit("The recording is too long. Please keep it under 30 seconds.")

    print("\nWITHOUT keyterms:\n" + transcribe(api_key))
    print("\nWITH keyterms:\n" + transcribe(api_key, KEYTERMS))


if __name__ == "__main__":
    main()
