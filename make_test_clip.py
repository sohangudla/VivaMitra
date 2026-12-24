"""Make myvoice.wav with Sarvam's Bulbul voice, for testing transcription.

This is a COMPUTER voice, used only until I record my own.
Run it with:  python make_test_clip.py
"""
import base64
import io
import os
import sys
import wave
from pathlib import Path

import requests
from dotenv import load_dotenv

FOLDER = Path(__file__).parent
AUDIO_FILE = FOLDER / "myvoice.wav"
URL = "https://api.sarvam.ai/text-to-speech"
SPEAKER = "pooja_te_conversation"
TEXT = (
    "Setup time అంటే, clock edge కి ముందు data stable గా ఉండాలి. "
    "Hold time అంటే, clock edge తర్వాత కూడా data stable గా ఉండాలి. "
    "లేకపోతే flip-flop metastability లోకి వెళ్తుంది."
)


def main():
    load_dotenv(FOLDER / ".env")
    api_key = os.getenv("SARVAM_API_KEY")
    if not api_key:
        sys.exit("SARVAM_API_KEY not found. Is the key saved in .env?")
    if AUDIO_FILE.exists():
        sys.exit("myvoice.wav already exists, so I won't replace it.")

    response = requests.post(
        URL,
        headers={"api-subscription-key": api_key},
        json={
            "text": TEXT,
            "language_code": "te-IN",
            "model": "bulbul:v4-flash",
            "speaker": SPEAKER,
            "speech_sample_rate": 16000,
            "output_audio_codec": "wav",
        },
        timeout=60,
    )
    if response.status_code != 200:
        sys.exit(f"Sarvam returned error {response.status_code}: {response.text}")

    # Sarvam can return the speech in several pieces, each one a small WAV file.
    # Turn each piece from base64 text into bytes, then join them into one WAV.
    pieces = response.json()["audios"]
    with wave.open(str(AUDIO_FILE), "wb") as output:
        for number, piece in enumerate(pieces):
            with wave.open(io.BytesIO(base64.b64decode(piece))) as part:
                if number == 0:
                    output.setparams(part.getparams())
                output.writeframes(part.readframes(part.getnframes()))
    print(f"Audio pieces joined: {len(pieces)}")
    print(f"Saved {AUDIO_FILE.name} ({len(TEXT)} characters spoken)")


if __name__ == "__main__":
    main()
