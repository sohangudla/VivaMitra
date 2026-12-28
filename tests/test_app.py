"""Tests that use saved Sarvam replies. They never call Sarvam or spend credits.

Run them with:  python -m pytest
"""
import base64
import io
import json
import sys
import wave
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from pypdf import PdfWriter

sys.path.insert(0, str(Path(__file__).parent.parent))
import examiner
import limits
import main
import notes_file
import sarvam_client

SAMPLES = Path(__file__).parent / "samples"
NOTES = (main.SAMPLE.parent / "notes.md").read_text(encoding="utf-8").strip()
HOLD_LINE = "Hold time is the minimum time data must stay stable after the active clock edge."


def sample(name):
    return json.loads((SAMPLES / name).read_text(encoding="utf-8"))


def chat_reply(**fields):
    return {"choices": [{"message": {"content": json.dumps(fields)}}]}


def question_reply(text="What is hold time?", needed=("point one", "point two")):
    return chat_reply(question=text, needed_points=list(needed), keyterms=["hold time"])


def prism_reply(*chances, partly=0.0):
    """Prism's reply, from the chance that each point was right (or partly right)."""
    answers = {
        str(i): {"type": "choice", "probabilities": {"correct": c, "partly": partly, "wrong": 0.0, "missing": 1 - c - partly}}
        for i, c in enumerate(chances)
    }
    return {"answers": answers}


def line_reply(choice):
    """Prism's reply when it picks a line of the notes."""
    return {"answers": {"0": {"type": "choice", "probabilities": {"1": 0.1, choice: 0.8}}}}


def small_wav(frames=100):
    file = io.BytesIO()
    with wave.open(file, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(22050)
        wav.writeframes(b"\0\0" * frames)
    return file.getvalue()


def small_pdf(pages=1):
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(200, 200)
    file = io.BytesIO()
    writer.write(file)
    return file.getvalue()


class FakeResponse:
    def __init__(self, status_code, data=None, content=b""):
        self.status_code = status_code
        self.data = data
        self.content = content
        self.text = str(data)

    def json(self):
        return self.data

    def raise_for_status(self):
        assert self.status_code == 200


class FakeSarvam:
    """Stands in for the internet and hands out prepared replies."""

    def __init__(self):
        self.chat = []  # replies to give, in order
        self.prism = []  # replies about the needed points, in order
        # These are asked for at the same time, so they are not kept in order.
        self.line = line_reply("2")
        self.disagree = []  # how sure Prism is that an expected answer is wrong, in order
        self.english = chat_reply(text="Data must be stable.")
        self.speech = {"audios": [base64.b64encode(small_wav()).decode()]}
        self.transcript = sample("transcript.json")
        self.errors = {}  # part of an address -> error codes to give first
        self.job_statuses = ["running", "completed"]
        self.document = NOTES
        self.pages = 1
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((url, kwargs))
        for part, codes in self.errors.items():
            if part in url and codes:
                return FakeResponse(codes.pop(0), {"error": "test"})
        if url.endswith("/chat/completions"):
            prompt = kwargs["json"]["messages"][0]["content"]
            if prompt == examiner.ENGLISH_PROMPT:
                return FakeResponse(200, self.english)
            return FakeResponse(200, self.chat.pop(0))
        if url.endswith("/systemone"):
            if "notes" in kwargs["json"]["state"]:
                chance = self.disagree.pop(0) if self.disagree else 0.0
                points = kwargs["json"]["questions"]
                return FakeResponse(200, {"answers": {
                    i: {"probabilities": {"agree": 1 - chance, "disagree": chance}} for i in points
                }})
            if "fact" in kwargs["json"]["state"]:
                return FakeResponse(200, self.line)
            if "left_out" in kwargs["json"]["questions"]["0"]["criteria"]:
                return FakeResponse(200, {"answers": {"0": {"probabilities": {"said": 1, "left_out": 0, "not_asked": 0}}}})
            return FakeResponse(200, self.prism.pop(0))
        if url.endswith("/text-to-speech"):
            return FakeResponse(200, self.speech)
        if url.endswith("/speech-to-text"):
            return FakeResponse(200, self.transcript)
        if url.endswith("/translate"):
            return FakeResponse(200, {"translated_text": "Hold time అంటే ఏమిటి?"})
        if url.endswith("/job/parse"):
            return FakeResponse(201, {"job_id": "job1", "status": "pending"})
        if url.endswith("/job1/status"):
            return FakeResponse(200, {
                "status": self.job_statuses.pop(0), "usage": {"pages_processed": self.pages},
            })
        if url.endswith("/job1/download-url"):
            return FakeResponse(200, {"url": "https://files.example/output.zip"})
        raise AssertionError("Unexpected address: " + url)

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        file = io.BytesIO()
        with zipfile.ZipFile(file, "w") as archive:
            archive.writestr("notes.pdf/notes.md", self.document)
            archive.writestr("manifest.json", "{}")
        return FakeResponse(200, content=file.getvalue())

    def will_mark(self, *chances):
        """Prepare Prism's marks for one answer."""
        self.prism.append(prism_reply(*chances))

    def sent_to(self, address):
        return [kwargs["json"] for url, kwargs in self.calls if url.endswith(address)]

    def chats(self, prompt):
        """What we sent to the writer with this prompt."""
        messages = [sent["messages"] for sent in self.sent_to("/chat/completions")]
        return [user["content"] for system, user in messages if system["content"] == prompt]


@pytest.fixture(autouse=True)
def fake(monkeypatch):
    fake = FakeSarvam()
    monkeypatch.setattr(sarvam_client.requests, "request", fake.request)
    monkeypatch.setattr(sarvam_client.requests, "get", fake.get)
    monkeypatch.setattr(sarvam_client.time, "sleep", lambda seconds: None)
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    for name in limits.DEFAULTS:
        monkeypatch.delenv(name, raising=False)
    limits._used.clear()
    main.sessions.clear()
    return fake


@pytest.fixture
def client():
    return TestClient(main.app)


def start(client, fake, question=None, **request):
    fake.chat += [sample("topics.json"), question or question_reply()]
    return client.post("/api/start", **(request or {"data": {"notes": NOTES}}))


def answer(client, session_id, audio=b"fake audio", url="/api/answer"):
    return client.post(
        url,
        data={"session_id": session_id},
        files={"audio": ("answer", audio, "audio/webm;codecs=opus")},
    )


# ---- One question, with real saved replies ----

def test_start_and_mark_with_real_replies(client, fake):
    started = start(client, fake, sample("question.json")).json()
    assert started["number"] == 1 and started["total"] == 6
    assert 1 <= len(started["topics"]) <= 6
    assert started["notes"] == NOTES
    assert base64.b64decode(started["audio"]).startswith(b"RIFF")

    fake.prism.append(sample("prism_points.json"))
    fake.line = sample("prism_line.json")
    fake.english = sample("english.json")
    reply = answer(client, started["session_id"])
    assert reply.status_code == 200
    result = reply.json()
    assert result["transcript"] == sample("transcript.json")["transcript"]
    assert result["spoken_feedback"].startswith(f"{result['score']} out of 5.")
    assert result["evidence_quote"] in started["notes"]  # so the page can highlight it

    sent = [kwargs for url, kwargs in fake.calls if url.endswith("/speech-to-text")][0]
    assert sent["data"]["model"] == "saaras:v4" and sent["data"]["mode"] == "codemix"
    assert sent["files"]["file"][2] == "audio/webm"
    assert isinstance(json.loads(sent["data"]["keyterms"]), list)


def test_key_never_reaches_the_browser(client, fake):
    assert "test-key" not in client.get("/").text
    assert "test-key" not in start(client, fake).text


# ---- Sample notes and typed answers ----

def test_sample_notes_start_without_spending(client, fake):
    started = client.post("/api/sample").json()
    assert fake.calls == []
    assert started["notes"] == NOTES  # run make_sample.py again if the notes were changed
    assert len(started["topics"]) >= 4 and started["total"] == 6
    assert base64.b64decode(started["audio"]).startswith(b"RIFF")

    fake.prism.append(prism_reply(*[0.9] * len(main.sessions[started["session_id"]]["current"]["needed_points"])))
    assert answer(client, started["session_id"]).json()["score"] == 5
    again = client.post("/api/sample").json()
    assert main.sessions[again["session_id"]]["current"]["mark"] is None  # a fresh start


def test_typed_answer_is_marked_without_listening(client, fake):
    session_id = start(client, fake).json()["session_id"]
    fake.will_mark(0.9, 0.1)
    send = lambda text: client.post("/api/answer", data={"session_id": session_id, "text": text})
    result = send(" Data stable గా ఉండాలి ").json()
    assert result["score"] == 3 and result["transcript"] == "Data stable గా ఉండాలి"
    calls = len(fake.calls)
    assert not any("/speech-to-text" in url for url, _ in fake.calls)
    assert [send(text).status_code for text in ("", " . ", "a" * 1001)] == [400] * 3
    assert len(fake.calls) == calls


# ---- Uploads ----

def upload(client, fake, content, name="notes.pdf"):
    return start(client, fake, files={"file": (name, content)})


def test_pdf_upload(client, fake):
    reply = upload(client, fake, small_pdf(20))
    assert reply.status_code == 200
    assert reply.json()["notes"] == NOTES
    sent = [kwargs for url, kwargs in fake.calls if url.endswith("/job/parse")][0]
    assert sent["data"]["output_format"] == "md"
    # The private download link must not be given our key.
    download = [kwargs for url, kwargs in fake.calls if "files.example" in url][0]
    assert "headers" not in download


def small_office(*names, size=1):
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in names:
            archive.writestr(name, b"0" * size)
    return file.getvalue()


@pytest.mark.parametrize("name, content, sent_as", [
    ("notes.jpg", b"\xff\xd8\xff photo", "image/jpeg"),
    ("IMG_1.HEIC", b"iphone photo", "image/heic"),
    ("notes.docx", small_office("word/document.xml"), notes_file.SARVAM_TYPES["docx"]),
    ("notes.pptx", small_office("ppt/slides/slide1.xml"), notes_file.SARVAM_TYPES["pptx"]),
    ("wrong-name.txt", small_pdf(), "application/pdf"),
])
def test_other_files_go_to_document_ai(client, fake, name, content, sent_as):
    assert upload(client, fake, content, name).status_code == 200
    sent = [kwargs for url, kwargs in fake.calls if url.endswith("/job/parse")][0]
    assert sent["files"]["file"][2] == sent_as


def small_excel():
    book = Workbook()
    book.active.append(["Hold time", None, HOLD_LINE])
    file = io.BytesIO()
    book.save(file)
    return file.getvalue()


@pytest.mark.parametrize("name, content, text", [
    ("notes.txt", ("మీరు " + HOLD_LINE).encode("utf-8-sig"), "మీరు " + HOLD_LINE),
    ("notes.txt", HOLD_LINE.encode("utf-16"), HOLD_LINE),
    ("adder.v", HOLD_LINE.encode(), HOLD_LINE),
    ("notes.xlsx", small_excel(), "Hold time | " + HOLD_LINE),
])
def test_text_and_excel_are_read_for_free(client, fake, name, content, text):
    assert notes_file.read_notes(name, content, "me") == text
    assert fake.calls == []


@pytest.mark.parametrize("name, content", [
    ("notes.pdf", small_pdf(21)),
    ("notes.pdf", b"%PDF broken"),
    ("notes.docx", b"broken"),
    ("notes.xlsx", b"broken"),
    ("notes.xlsx", small_office("other.xml")),
    ("notes.pptx", small_office(*[f"ppt/slides/slide{i}.xml" for i in range(21)])),
    ("video.mp4", b"\0\0\0 video"),
    ("notes", b"\x81\x82\x83"),
])
def test_bad_files_are_refused_before_spending(client, fake, name, content):
    assert upload(client, fake, content, name).status_code == 400
    assert fake.calls == []


def test_huge_files_are_refused(client, fake, monkeypatch):
    monkeypatch.setattr(notes_file, "MAX_UNZIPPED", 5_000)
    bomb = small_office("word/document.xml", size=10_000)
    assert upload(client, fake, bomb, "notes.docx").status_code == 400
    monkeypatch.setattr(notes_file, "MAX_FILE", 10)
    assert upload(client, fake, b"a" * 11, "notes.txt").status_code == 400
    assert fake.calls == []


def test_long_notes_are_cut_and_only_the_useful_part_is_sent(client, fake):
    filler = "".join(f"Line {i} talks about some other thing here.\n" for i in range(2000))
    reply = upload(client, fake, (HOLD_LINE + "\n" + filler).encode(), "notes.txt").json()
    assert reply["was_cut"] and len(reply["notes"]) <= main.MAX_NOTES
    lines = examiner.related_lines(reply["notes"], "How long must data stay stable after the edge?")
    assert HOLD_LINE in lines and len(lines) == examiner.MAX_LINES


def test_unreadable_file_is_explained(client, fake):
    fake.job_statuses = ["failed"]
    reply = upload(client, fake, small_pdf())
    assert reply.status_code == 422 and "paste" in reply.json()["detail"]


def test_file_that_sarvam_refuses_is_explained(client, fake):
    fake.errors = {"/job/parse": [422]}
    assert "20 pages" in upload(client, fake, small_pdf()).json()["detail"]


def test_file_with_almost_no_text_is_explained(client, fake):
    fake.document = "blur"
    assert upload(client, fake, small_pdf()).status_code == 422


def test_slow_document_gives_up(client, fake, monkeypatch):
    monkeypatch.setattr(sarvam_client, "PARSE_WAIT", -1)
    assert upload(client, fake, small_pdf()).status_code == 504


# ---- The six-question viva ----

def test_full_session(client, fake):
    session_id = start(client, fake).json()["session_id"]
    for number in range(1, 7):
        fake.will_mark(0.9, 0.1)
        result = answer(client, session_id).json()
        assert result["last_question"] == (number == 6)
        if number < 6:
            fake.chat.append(question_reply(f"What is fact number {number}?"))
        reply = client.post("/api/next", data={"session_id": session_id}).json()
        assert reply["done"] == (number == 6)
    assert reply["report"]["overall"] == 3


def test_must_answer_before_next(client, fake):
    session_id = start(client, fake).json()["session_id"]
    assert client.post("/api/next", data={"session_id": session_id}).status_code == 400


def test_failed_next_question_loses_nothing(client, fake):
    session_id = start(client, fake).json()["session_id"]
    fake.will_mark(0.9, 0.1)
    answer(client, session_id)
    fake.chat = [question_reply("...")] * examiner.QUESTION_TRIES
    assert client.post("/api/next", data={"session_id": session_id}).status_code == 502
    fake.chat = [question_reply("What is setup time?")]
    assert client.post("/api/next", data={"session_id": session_id}).json()["number"] == 2


def test_recording_again_replaces_the_mark(client, fake):
    session_id = start(client, fake).json()["session_id"]
    for chances in [(0.9, 0.1), (0.9, 0.9)]:
        fake.will_mark(*chances)
        answer(client, session_id)
    checks = [sent for sent in fake.sent_to("/systemone") if "student_answer" in sent["state"]]
    first, second = [sent["questions"] for sent in checks]
    assert first == second and "point two" in first["1"]["instructions"]  # the same list
    session = main.sessions[session_id]
    assert session["current"]["mark"]["score"] == 5 and session["history"] == []


def turn(topic, action, score):
    return {"topic": topic, "action": action, "score": score}


@pytest.mark.parametrize("history, expected", [
    ([], ("new_topic", 0)),
    ([turn(0, "new_topic", 3)], ("followup", 0)),
    ([turn(0, "new_topic", 4)], ("new_topic", 1)),
    ([turn(0, "new_topic", 5)], ("harder", 0)),
    ([turn(0, "new_topic", 0), turn(0, "followup", 0)], ("new_topic", 1)),
    ([turn(0, "new_topic", 4), turn(1, "new_topic", 1), turn(1, "followup", 1)], ("new_topic", 1)),
])
def test_what_to_ask_next(history, expected):
    assert examiner.plan_next(history, 2) == expected


def test_followup_is_about_the_missed_point(client, fake):
    session_id = start(client, fake).json()["session_id"]
    fake.will_mark(0.9, 0.3)  # not sure about point two, so ask about it
    answer(client, session_id)
    fake.chat.append(question_reply("Before or after which edge?"))
    reply = client.post("/api/next", data={"session_id": session_id}).json()
    assert reply["action"] == "followup"
    assert "<missed>point two</missed>" in fake.chats(examiner.QUESTION_PROMPT)[-1]


def test_repeated_question_is_retried(fake):
    fake.chat = [question_reply("what is HOLD time"), question_reply("What is setup time?")]
    result = examiner.make_question(NOTES, [HOLD_LINE], asked=["What is hold time?"])
    assert result["question"] == "What is setup time?"


# ---- Report and weak topics ----

def names(*topics):
    return [{"name": name, "lines": [HOLD_LINE]} for name in topics]


def test_report_gives_topic_averages_and_the_two_weakest():
    history = [turn(0, "new_topic", 5), turn(1, "new_topic", 3), turn(1, "followup", 0),
               turn(2, "new_topic", 0), turn(3, "new_topic", 4)]
    report = examiner.make_report(names("A", "B", "C", "D", "E"), history)
    assert [topic["score"] for topic in report["topics"]] == [5, 1.5, 0, 4, None]
    assert report["weakest"] == [2, 1]  # weakest first, never the topic that was not asked
    assert report["overall"] == 2.4


def test_full_marks_leave_no_weak_topics():
    assert examiner.make_report(names("A", "B"), [turn(0, "new_topic", 5)])["weakest"] == []


def finish(client, fake, session_id, total, chance):
    for number in range(total):
        fake.will_mark(chance, chance)
        assert answer(client, session_id).json()["last_question"] == (number == total - 1)
        if number < total - 1:
            fake.chat.append(question_reply(f"What is fact {session_id} {number}?"))
        reply = client.post("/api/next", data={"session_id": session_id}).json()
    return reply["report"]


def test_practise_weak_topics(client, fake):
    started = start(client, fake).json()
    practise = lambda: client.post("/api/practise-weak", data={"session_id": started["session_id"]})
    assert practise().status_code == 400  # the viva is not finished

    report = finish(client, fake, started["session_id"], 6, chance=0.1)
    weak = [report["topics"][number]["name"] for number in report["weakest"]]
    fake.chat.append(question_reply("What is a new question?"))
    practice = practise().json()
    assert practice["topics"] == weak and practice["total"] == 2 * len(weak)
    assert "What is hold time?" in fake.chats(examiner.QUESTION_PROMPT)[-1]  # do not repeat it

    better = finish(client, fake, practice["session_id"], practice["total"], chance=0.9)
    assert better["overall"] == 5 and better["weakest"] == []
    reply = client.post("/api/practise-weak", data={"session_id": practice["session_id"]})
    assert reply.status_code == 400  # nothing weak is left


# ---- Say it in English ----

def test_english_answer_is_spoken_once(client, fake):
    session_id = start(client, fake).json()["session_id"]
    say = lambda: client.post("/api/say-english", data={"session_id": session_id})
    assert say().status_code == 400  # nothing answered yet
    fake.will_mark(0.9, 0.1)
    answer(client, session_id)
    assert say().json()["audio"]
    calls = len(fake.calls)
    assert say().json()["audio"] and len(fake.calls) == calls  # kept, not paid for twice


def test_practice_compares_points_but_keeps_the_score(client, fake):
    session_id = start(client, fake).json()["session_id"]
    fake.will_mark(0.9, 0.1)
    answer(client, session_id)
    fake.prism.append(prism_reply(0.9, 0.9))
    points = answer(client, session_id, url="/api/practice").json()["points"]
    assert [(p["before"], p["after"]) for p in points] == [("covered", "covered"), ("missed", "covered")]
    assert main.sessions[session_id]["current"]["mark"]["score"] == 3


def test_wrong_answer_gets_no_interview_answer(fake):
    fake.will_mark(0.1, 0.1)
    assert mark()["interview_answer"] == ""
    assert fake.chats(examiner.ENGLISH_PROMPT) == []


def test_english_writer_never_sees_the_missed_points(fake):
    fake.will_mark(0.9, 0.1)
    examiner.mark_answer(NOTES, "Q?", ["the right one", "the missed one"], "answer", "te-IN")
    sent = fake.chats(examiner.ENGLISH_PROMPT)[0]
    assert "the right one" in sent and "the missed one" not in sent


def test_full_answer_gets_nothing_added(fake):
    fake.will_mark(0.9, 0.9)
    result = mark()
    assert result["interview_answer"] and result["added_point"] == ""


def test_tip_for_a_left_out_word_keeps_full_marks(monkeypatch):
    line = "- The period is clock-to-Q delay + maximum logic delay + setup time."
    asked = []

    def fake_decide(chance):
        def decide(state, questions):
            asked.append(questions)
            return [{"said": 1 - chance, "left_out": chance, "not_asked": 0}]
        return decide

    def tip(answer="logic delay", question="What is in the period?", points=("logic delay",)):
        return examiner.find_left_out_word(question, points, line, answer)

    monkeypatch.setattr(sarvam_client, "decide", fake_decide(0.9))
    assert tip() == "maximum"
    monkeypatch.setattr(sarvam_client, "decide", fake_decide(0.6))
    assert tip("అత్యధిక logic delay") == ""  # said it in Telugu
    asked.clear()
    assert tip("the Maximum logic delay") == ""  # said it in English
    assert tip(question="What is the maximum logic delay part of?") == ""
    assert tip(points=("setup time",)) == ""  # the question was about another part
    assert asked == []  # none of these three needed a call

    def broken(state, questions):
        raise sarvam_client.SarvamError("Sarvam is busy")
    monkeypatch.setattr(sarvam_client, "decide", broken)
    assert tip() == ""  # a failed tip never loses the mark


def test_no_tip_when_marks_were_lost(fake):
    fake.will_mark(0.9, 0.1)
    assert mark()["left_out_word"] == ""


def test_made_up_number_is_not_taught(fake):
    fake.will_mark(0.9, 0.1)
    fake.english = chat_reply(text="It is 999 ns.")
    assert mark()["interview_answer"] == "a."  # the point itself is used instead


# ---- Marking checks ----

def mark(answer="answer"):
    return examiner.mark_answer(NOTES, "Q?", ["a", "b"], answer, "te-IN")


def test_feedback_follows_the_students_language(fake):
    fake.will_mark(0.9, 0.1)
    assert mark("Data stable గా ఉండాలి")["spoken_feedback"] == "3 out of 5. మీరు ఇది సరిగ్గా చెప్పలేదు: b."
    fake.will_mark(0.9, 0.1)
    assert mark("Data must be stable")["spoken_feedback"] == "3 out of 5. You did not explain this correctly: b."
    fake.will_mark(0.9, 0.9)
    assert "You covered every point." in mark("Data must be stable")["spoken_feedback"]


def test_half_right_answer_is_not_called_wrong(fake):
    """A tester got 3 out of 5 but was told "You did not explain this correctly"."""
    fake.prism.append(prism_reply(0.05, 0.05, partly=0.9))
    assert mark("Data must be stable")["spoken_feedback"] == "3 out of 5. You said only part of this: a. b."


def test_remark_names_the_missed_point_before_a_partly_right_one():
    remark = examiner.make_remark("English", ["a", "b"], ["a"], "en-IN")
    assert remark == "You did not explain this correctly: b."


@pytest.mark.parametrize("results, score", [
    (["right"], 5), (["missed"], 0), (["unsure"], 0), (["partly"], 3), (["right", "partly"], 4),
    (["right", "missed"], 3), (["right", "missed", "missed"], 2),
    (["right", "right", "missed"], 3), (["right"] * 3 + ["unsure"], 4),
])
def test_score_comes_from_the_points(results, score):
    assert examiner.work_out_score(results) == score


def test_points_are_sorted_by_how_sure_prism_is(fake):
    fake.prism = [prism_reply(0.5, 0.49, 0.21, 0.2)]
    results = examiner.check_points("Q?", ["a", "b", "c", "d"], "answer")
    assert results == ["right", "unsure", "unsure", "missed"]


def test_unsure_points_are_shown_but_do_not_count(fake):
    fake.will_mark(0.9, 0.3)
    result = mark()
    assert result["score"] == 3
    assert result["unsure_points"] == ["b"] and result["missed_points"] == []


def test_half_an_answer_gets_half_marks(client, fake):
    session_id = start(client, fake).json()["session_id"]
    fake.prism.append(prism_reply(0.4, 0.0, partly=0.5))  # both points were only partly said
    result = answer(client, session_id).json()
    assert result["score"] == 3
    assert result["partly_points"] and not result["correct_points"] and not result["missed_points"]
    fake.prism.append(prism_reply(0.9, 0.1, partly=0.05))
    points = answer(client, session_id, url="/api/practice").json()["points"]
    assert [(p["before"], p["after"]) for p in points] == [("partly covered", "covered"), ("partly covered", "missed")]
    fake.chat.append(question_reply("Before or after which edge?"))
    assert client.post("/api/next", data={"session_id": session_id}).json()["action"] == "followup"


def test_supporting_line_is_taken_from_the_notes(fake):
    fake.will_mark(0.9, 0.1)
    result = mark()
    assert result["evidence_quote"].endswith(HOLD_LINE) and result["added_point"] == HOLD_LINE
    fake.will_mark(0.9, 0.1)
    fake.line = line_reply("none")
    result = mark()
    assert result["evidence_quote"] is None and result["added_point"] == "b"


def test_long_spoken_text_is_cut():
    assert len(examiner.shorten("word " * 100)) <= 250


# ---- Question checks ----

def test_keyterms_are_short_and_from_the_notes():
    terms = ["Setup time", "data must be stable before", "transistor", "Setup time", " hold time "]
    assert examiner.clean_keyterms(terms, NOTES) == ["Setup time", "hold time"]


def test_unusable_questions_are_refused():
    assert examiner.is_good_question("What is hold time?")
    assert not examiner.is_good_question("...")
    assert not examiner.is_good_question("<your question here>")
    assert not examiner.is_good_question("What is the period for the given example?")


def test_name_one_question_is_retried(fake):
    fake.chat = [question_reply("Name one way to fix it."), question_reply("How can it be fixed?")]
    assert examiner.make_question(NOTES, [HOLD_LINE])["question"] == "How can it be fixed?"
    assert not examiner.asks_for_some("Why must one signal settle?")


def test_expected_answer_with_a_wrong_sum_is_retried(fake):
    fake.chat = [question_reply(needed=["14 ns"]), question_reply(needed=["8 ns"])]
    result = examiner.make_question("1 ns + 6 ns + 1 ns = 8 ns", ["1 ns + 6 ns + 1 ns = 8 ns"])
    assert result["needed_points"] == ["8 ns"]


def test_expected_answer_against_the_notes_is_retried(fake):
    fake.disagree = [0.9, 0.1]
    fake.chat = [question_reply("Is hold before the edge?"), question_reply("When is hold time?")]
    assert examiner.make_question(NOTES, [HOLD_LINE])["question"] == "When is hold time?"


def test_viva_goes_on_if_topics_fail(fake):
    fake.chat = [chat_reply(topics=[])] * 2
    topics = examiner.find_topics("# A heading that is quite long\n" + HOLD_LINE)
    assert topics == [{"name": "Your notes", "lines": [HOLD_LINE]}]


def test_a_blank_topic_name_is_not_shown(fake):
    fake.chat += [chat_reply(topics=[{"name": "...", "line_numbers": [1]}])] * 2
    assert examiner.find_topics(NOTES)[0]["name"] == "Your notes"


def test_four_blank_questions_do_not_stop_the_viva(fake):
    fake.chat += [question_reply("...")] * 4 + [question_reply()]
    assert examiner.make_question(NOTES, [NOTES])["question"]


MALAYALAM = "സസ്യങ്ങൾ സൂര്യപ്രകാശം ഉപയോഗിച്ച്\nആഹാരം നിർമ്മിക്കുന്ന പ്രക്രിയയാണ്\nപ്രകാശസംശ്ലേഷണം.\n\nഇത് ഇലകളിലെ ഹരിതകത്തിൽ നടക്കുന്നത്."


def test_indian_language_notes_are_read_again_and_joined(fake):
    fake.job_statuses = ["completed", "completed"]
    fake.document = MALAYALAM
    text = notes_file.read_notes("photo.png", b"\x89PNG photo", "me")
    settings = [kwargs["data"].get("language") for url, kwargs in fake.calls if url.endswith("/job/parse")]
    assert settings == ["en-IN", None]
    first, second = [line for line in text.split("\n") if line]
    assert first.startswith("സസ്യങ്ങൾ") and first.endswith("പ്രകാശസംശ്ലേഷണം.")
    assert second.startswith("ഇത്")


def test_english_notes_are_read_once_and_not_changed(fake):
    fake.job_statuses = ["completed"]
    assert notes_file.read_notes("notes.pdf", small_pdf(), "me") == NOTES


def test_lists_and_tables_are_not_joined():
    text = "- one long list item here\n- two long list items here\n1. a numbered line here\n| a | table row is here |\n| b | table row is here |"
    assert notes_file.join_lines(text) == text


def test_question_in_the_students_language(client, fake):
    session_id = start(client, fake).json()["session_id"]
    replies = [client.post("/api/translate-question", data={"session_id": session_id}).json() for _ in range(2)]
    assert replies[0]["text"] == "Hold time అంటే ఏమిటి?" and replies[0]["audio"]
    assert replies[0] == replies[1] and len(fake.sent_to("/translate")) == 1  # paid for once
    assert fake.sent_to("/translate")[0]["target_language_code"] == "te-IN"


def test_english_answer_never_gets_a_malayalam_line(monkeypatch, fake):
    fake.will_mark(0.9, 0.1)
    monkeypatch.setattr(examiner, "find_supporting_line", lambda notes, point: "ഇത് ഇലകളിൽ നടക്കുന്നത്.")
    result = mark()
    assert result["added_point"] == "b" and result["evidence_quote"].startswith("ഇത്")


def test_questions_use_new_lines_first(fake):
    fake.chat = [question_reply()]
    assert examiner.make_question(NOTES, ["old line", HOLD_LINE], used_lines=["old line"])["line"] == HOLD_LINE


# ---- Daily limits ----

def sample_viva(client):
    return client.post("/api/sample")


def test_each_visitor_has_a_limit(client, monkeypatch):
    client.get("/")  # gives this browser its cookie
    assert [sample_viva(client).status_code for _ in range(11)] == [200] * 10 + [429]
    assert sample_viva(client).json()["demo"] == main.DEMO_VIDEO
    friend = TestClient(main.app)  # same address, but another browser
    friend.get("/")
    assert sample_viva(friend).status_code == 200


def test_everyone_shares_a_daily_limit(client, monkeypatch):
    monkeypatch.setenv("VIVAS_PER_DAY", "2")
    codes = []
    for _ in range(3):
        browser = TestClient(main.app)
        browser.get("/")
        codes.append(sample_viva(browser).status_code)
    assert codes == [200, 200, 429]


def test_limits_start_again_the_next_day(client, monkeypatch):
    monkeypatch.setenv("VIVAS_PER_VISITOR", "1")
    assert [sample_viva(client).status_code for _ in range(2)] == [200, 429]
    monkeypatch.setattr(limits, "_day", None)
    assert sample_viva(client).status_code == 200


def test_failed_start_is_not_counted(client, fake, monkeypatch):
    monkeypatch.setenv("VIVAS_PER_VISITOR", "1")
    assert client.post("/api/start", data={"notes": "hi"}).status_code == 400
    assert start(client, fake).status_code == 200


def test_page_limit_counts_the_real_pages(client, fake):
    fake.pages = 15  # a Word file does not tell us its pages until it is read
    word = small_office("word/document.xml")
    assert upload(client, fake, word, "notes.docx").status_code == 200
    calls = len(fake.calls)
    reply = upload(client, fake, small_pdf(6))
    assert reply.status_code == 429 and "pages is 20" in reply.json()["detail"]
    assert len(fake.calls) == calls  # refused before spending


def test_unreadable_file_gives_the_pages_back(client, fake):
    fake.job_statuses = ["failed", "completed"]
    assert upload(client, fake, small_pdf(20)).status_code == 422
    assert upload(client, fake, small_pdf(20)).status_code == 200


def test_tries_for_one_question_are_limited(client, fake):
    session_id = start(client, fake).json()["session_id"]
    for _ in range(main.MAX_TRIES):
        fake.will_mark(0.9, 0.1)
        assert answer(client, session_id).status_code == 200
    calls = len(fake.calls)
    assert answer(client, session_id).status_code == 400
    assert answer(client, session_id, url="/api/practice").status_code == 400
    assert len(fake.calls) == calls
    fake.chat.append(question_reply("What is setup time?"))
    assert client.post("/api/next", data={"session_id": session_id}).status_code == 200


def test_costs_are_added_up_and_stop_at_the_budget(client, fake, monkeypatch):
    session_id = start(client, fake).json()["session_id"]
    before = main.sessions[session_id]["bill"]["rupees"]
    fake.english = {**chat_reply(text="Data is stable."), "usage": {"prompt_tokens": 100_000}}
    fake.will_mark(0.9, 0.1)
    remark = answer(client, session_id).json()["spoken_feedback"]
    spent = main.sessions[session_id]["bill"]["rupees"] - before
    voice = len(remark) * 0.002
    assert spent == pytest.approx(1 + voice + 0.49 * 28 / 60)  # English answer, voice and listening

    monkeypatch.setenv("RUPEES_PER_DAY", "1")
    calls = len(fake.calls)
    assert answer(client, session_id).status_code == 429 and len(fake.calls) == calls
    assert sample_viva(client).status_code == 429  # do not start what cannot be marked


# ---- Things that go wrong ----

def test_silent_recording_is_not_marked(client, fake):
    session_id = start(client, fake).json()["session_id"]
    fake.transcript = {"transcript": " . "}
    calls_before = len(fake.calls)
    assert answer(client, session_id).status_code == 400
    assert len(fake.calls) == calls_before + 1  # transcribed, but never marked


def test_one_stray_letter_from_silence_is_not_marked(client, fake):
    """A silent recording on the live site came back as "ఆ." and was marked 0."""
    session_id = start(client, fake).json()["session_id"]
    calls_before = len(fake.calls)
    fake.transcript = {"transcript": "ఆ."}
    reply = answer(client, session_id)
    assert reply.status_code == 400 and "could not hear" in reply.json()["detail"]
    assert len(fake.calls) == calls_before + 1  # transcribed, but never marked


def test_short_real_answers_still_count():
    assert all(main.heard_words(text) for text in ("Q", "1.", "అవును", "no"))
    assert not any(main.heard_words(text) for text in ("", " . ", "ఆ.", "अ"))


def test_recording_that_sarvam_refuses_is_explained(client, fake):
    session_id = start(client, fake).json()["session_id"]
    fake.errors = {"/speech-to-text": [400]}
    assert "record again" in answer(client, session_id).json()["detail"]


def test_empty_recording_and_old_session(client, fake):
    session_id = start(client, fake).json()["session_id"]
    assert answer(client, session_id, b"").status_code == 400
    assert answer(client, "unknown").status_code == 404


def test_empty_file_is_explained(client, fake):
    reply = client.post("/api/start", files={"file": ("empty.txt", b"", "text/plain")})
    assert reply.status_code == 422 and "not find enough text" in reply.json()["detail"]
    assert fake.calls == []


def test_api_pages_are_not_public(client):
    assert [client.get(page).status_code for page in ("/docs", "/redoc", "/openapi.json")] == [404] * 3


def test_short_notes_are_refused(client, fake):
    assert client.post("/api/start", data={"notes": "hi"}).status_code == 400
    assert fake.calls == []


def test_no_credits_is_not_retried(client, fake):
    fake.errors = {"/chat": [402]}
    reply = client.post("/api/start", data={"notes": NOTES})
    assert reply.status_code == 402 and "credits" in reply.json()["detail"]
    assert len(fake.calls) == 1


def test_rate_limit_waits_and_retries(client, fake):
    fake.errors = {"/chat": [429]}
    assert start(client, fake).status_code == 200


def test_question_still_shows_if_voice_fails(client, fake):
    fake.errors = {"/text-to-speech": [400]}
    reply = start(client, fake)
    assert reply.status_code == 200 and reply.json()["audio"] is None


def test_telugu_feedback_uses_the_telugu_setting(fake):
    sarvam_client.speak("మీరు hold time చెప్పలేదు.", "te-IN")
    sarvam_client.speak("You missed hold time.", "te-IN")
    assert [kwargs["json"]["language_code"] for _, kwargs in fake.calls] == ["te-IN", "en-IN"]


@pytest.mark.parametrize("language", sarvam_client.LANGUAGES)
def test_every_language_is_used_from_start_to_remark(client, fake, language):
    all_right, something_missed, only_part = examiner.REMARKS[language]
    session_id = client.post("/api/sample", data={"language": language}).json()["session_id"]
    fake.transcript = {"transcript": all_right}
    fake.will_mark(*[0.0] * len(main.sessions[session_id]["current"]["needed_points"]))
    assert something_missed in answer(client, session_id).json()["spoken_feedback"]
    heard = [kwargs["data"] for url, kwargs in fake.calls if url.endswith("/speech-to-text")]
    assert heard[0]["language_code"] == language
    assert fake.sent_to("/text-to-speech")[-1]["language_code"] == language


def test_unknown_language_is_refused(client, fake):
    assert client.post("/api/sample", data={"language": "fr-FR"}).status_code == 400
    assert fake.calls == []


def test_speech_in_two_pieces_is_joined(fake):
    piece = base64.b64encode(small_wav(100)).decode()
    fake.speech = {"audios": [piece, piece]}
    with wave.open(io.BytesIO(sarvam_client.speak("Hello", "te-IN"))) as wav:
        assert wav.getnframes() == 200
