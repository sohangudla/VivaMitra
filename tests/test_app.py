"""Tests that use saved Sarvam replies. They never call Sarvam or spend credits.

Run them with:  python -m pytest
"""
import base64
import copy
import io
import json
import sys
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))
import examiner
import main
import sarvam_client

NOTES = """Setup time is the minimum time the data must be stable before the clock edge.
Hold time is the minimum time the data must stay stable after the clock edge.
If setup time or hold time is violated, the flip-flop can enter metastability.
A two flip-flop synchronizer reduces the chance of metastability spreading."""


def sample(name):
    path = Path(__file__).parent / "samples" / name
    return json.loads(path.read_text(encoding="utf-8"))


def chat_reply(**fields):
    return {"choices": [{"message": {"content": json.dumps(fields)}}]}


def small_wav(frames=100):
    file = io.BytesIO()
    with wave.open(file, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(22050)
        wav.writeframes(b"\0\0" * frames)
    return file.getvalue()


class FakeSarvam:
    """Stands in for requests.post and hands out prepared replies."""

    def __init__(self):
        self.chat = []  # replies to give, in order
        self.speech = {"audios": [base64.b64encode(small_wav()).decode()]}
        self.transcript = sample("transcript.json")
        self.errors = []  # error codes to give before any reply
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if self.errors:
            return FakeResponse(self.errors.pop(0), {"error": "test"})
        if url.endswith("/chat/completions"):
            return FakeResponse(200, self.chat.pop(0))
        if url.endswith("/text-to-speech"):
            return FakeResponse(200, self.speech)
        return FakeResponse(200, self.transcript)


class FakeResponse:
    def __init__(self, status_code, data):
        self.status_code = status_code
        self.data = data
        self.text = str(data)

    def json(self):
        return self.data


@pytest.fixture(autouse=True)
def fake(monkeypatch):
    fake = FakeSarvam()
    monkeypatch.setattr(sarvam_client.requests, "post", fake.post)
    monkeypatch.setattr(sarvam_client.time, "sleep", lambda seconds: None)
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    main.sessions.clear()
    return fake


@pytest.fixture
def client():
    return TestClient(main.app)


def ask(client, fake):
    fake.chat.append(sample("question.json"))
    return client.post("/api/question", data={"notes": NOTES})


def answer(client, session_id, audio=b"fake audio"):
    return client.post(
        "/api/answer",
        data={"session_id": session_id},
        files={"audio": ("answer", audio, "audio/webm;codecs=opus")},
    )


# ---- The whole journey ----

def test_question_then_marked_answer(client, fake):
    asked = ask(client, fake).json()
    assert asked["question"].strip()
    assert base64.b64decode(asked["audio"]).startswith(b"RIFF")

    fake.chat.append(sample("marking.json"))
    reply = answer(client, asked["session_id"])
    result = reply.json()
    assert reply.status_code == 200
    assert result["transcript"] == sample("transcript.json")["transcript"]
    assert result["score"] in range(6)
    assert examiner.quote_is_in_notes(result["evidence_quote"], NOTES)

    url, sent = fake.calls[-2]  # the transcription call
    assert sent["data"]["model"] == "saaras:v4"
    assert sent["data"]["mode"] == "codemix"
    assert sent["files"]["file"][2] == "audio/webm"
    assert isinstance(json.loads(sent["data"]["keyterms"]), list)


def test_key_never_reaches_the_browser(client, fake):
    assert "test-key" not in client.get("/").text
    assert "test-key" not in ask(client, fake).text


# ---- Marking checks ----

GOOD = {"score": 3, "missed_points": ["Hold time"],
        "evidence_quote": "Hold time is the minimum time the data must stay stable after the clock edge."}


def test_made_up_quote_is_retried(fake):
    fake.chat = [chat_reply(**{**GOOD, "evidence_quote": "Made up line."}), chat_reply(**GOOD)]
    result = examiner.mark_answer(NOTES, "Q?", ["Hold time"], "A")
    assert result["evidence_quote"] == GOOD["evidence_quote"]


def test_two_made_up_quotes_show_no_line(fake):
    bad = chat_reply(**{**GOOD, "evidence_quote": "Made up line."})
    fake.chat = [bad, copy.deepcopy(bad)]
    result = examiner.mark_answer(NOTES, "Q?", ["Hold time"], "A")
    assert result["score"] == 3
    assert result["evidence_quote"] is None


@pytest.mark.parametrize("score", [-1, 6, 3.5, "3", True, None])
def test_bad_scores_are_rejected(fake, score):
    bad = chat_reply(**{**GOOD, "score": score})
    fake.chat = [bad, copy.deepcopy(bad)]
    with pytest.raises(sarvam_client.SarvamError):
        examiner.mark_answer(NOTES, "Q?", ["Hold time"], "A")


def test_every_recording_is_marked_against_the_same_points(client, fake):
    session_id = ask(client, fake).json()["session_id"]
    needed = main.sessions[session_id]["needed_points"]
    assert needed
    for _ in range(2):  # record, then record again
        fake.chat.append(sample("marking.json"))
        assert answer(client, session_id).status_code == 200
        sent_to_examiner = fake.calls[-1][1]["json"]["messages"][1]["content"]
        assert "\n".join("- " + point for point in needed) in sent_to_examiner


def test_cut_off_reply_is_retried(fake):
    fake.chat = [{"choices": [{"message": {"content": None}}]}, chat_reply(**GOOD)]
    assert examiner.mark_answer(NOTES, "Q?", ["Hold time"], "A")["score"] == 3


def test_quote_check_ignores_spacing():
    assert examiner.quote_is_in_notes("Hold  time is the\nminimum time", NOTES)
    assert not examiner.quote_is_in_notes("   ", NOTES)


def test_keyterms_are_short_and_from_the_notes():
    terms = ["Setup time", "data must be stable", "transistor", "Setup time", " hold time "]
    assert examiner.clean_keyterms(terms, NOTES) == ["Setup time", "hold time"]


def test_unusable_questions_are_refused():
    assert examiner.is_good_question("What is hold time?")
    assert not examiner.is_good_question("...")
    assert not examiner.is_good_question("What is the period for the given example?")


def test_unusable_question_is_retried(fake):
    bad = chat_reply(question="...", needed_points=["x"], keyterms=[])
    fake.chat = [bad, sample("question.json")]
    assert examiner.make_question(NOTES)[0] != "..."


def test_expected_answer_with_a_wrong_sum_is_refused():
    notes = "1 ns clock-to-Q + 6 ns logic + 1 ns setup = 8 ns"
    assert examiner.numbers_are_in_notes(["8 ns"], notes)
    assert examiner.numbers_are_in_notes(["present state"], notes)
    assert not examiner.numbers_are_in_notes(["14 ns"], notes)


def test_focus_is_a_real_line_and_not_a_heading():
    notes = "# Digital Electronics Notes for the Viva\n" + NOTES
    for _ in range(20):
        assert examiner.pick_focus(notes) in NOTES


# ---- Things that go wrong ----

def test_silent_recording_is_not_marked(client, fake):
    session_id = ask(client, fake).json()["session_id"]
    fake.transcript = {"transcript": " . "}
    calls_before = len(fake.calls)
    assert answer(client, session_id).status_code == 400
    assert len(fake.calls) == calls_before + 1  # transcribed, but never marked


def test_empty_recording_and_old_session(client, fake):
    session_id = ask(client, fake).json()["session_id"]
    assert answer(client, session_id, b"").status_code == 400
    assert answer(client, "unknown").status_code == 404


def test_short_notes_are_refused(client, fake):
    assert client.post("/api/question", data={"notes": "hi"}).status_code == 400
    assert fake.calls == []


def test_no_credits_is_not_retried(client, fake):
    fake.errors = [402]
    reply = client.post("/api/question", data={"notes": NOTES})
    assert reply.status_code == 402
    assert "credits" in reply.json()["detail"]
    assert len(fake.calls) == 1


def test_rate_limit_waits_and_retries(client, fake):
    fake.errors = [429]
    assert ask(client, fake).status_code == 200


def test_question_still_shows_if_voice_fails(client, fake):
    fake.speech = None
    real_post = fake.post

    def post(url, **kwargs):
        if url.endswith("/text-to-speech"):
            return FakeResponse(400, {"error": "test"})
        return real_post(url, **kwargs)

    sarvam_client.requests.post = post  # the fixture puts the original back
    reply = ask(client, fake)
    assert reply.status_code == 200
    assert reply.json()["audio"] is None


def test_speech_in_two_pieces_is_joined(fake):
    piece = base64.b64encode(small_wav(100)).decode()
    fake.speech = {"audios": [piece, piece]}
    with wave.open(io.BytesIO(sarvam_client.speak("Hello"))) as wav:
        assert wav.getnframes() == 200
