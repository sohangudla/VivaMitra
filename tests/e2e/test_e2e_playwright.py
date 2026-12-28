"""Comprehensive Playwright E2E + Accessibility + Security tests for VivaMitra.

Runs against the local QA server on port 8020 with mocked /api/* responses
so zero real Sarvam credits are spent.
"""
import base64
import io
import json
import re
import time
import wave
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE_URL = "http://127.0.0.1:8020"
ROOT = Path(__file__).resolve().parent.parent.parent
SHOTS = Path(__file__).resolve().parent / "screenshots"
SHOTS.mkdir(parents=True, exist_ok=True)


def make_wav_b64(frames=800):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * frames)
    return base64.b64encode(buf.getvalue()).decode()


FAKE_WAV = make_wav_b64()
SAMPLE_NOTES = (ROOT / "sample" / "notes.md").read_text(encoding="utf-8")
LANGUAGES = ["te-IN", "hi-IN", "ta-IN", "kn-IN", "ml-IN", "mr-IN", "bn-IN"]

RESULTS = []


def record_result(name, status, detail=""):
    RESULTS.append({"name": name, "status": status, "detail": detail})
    print(f"[{status}] {name}" + (f" -> {detail}" if detail else ""))


def new_browser(p, fake_mic=True):
    args = []
    if fake_mic:
        args += [
            "--use-fake-ui-for-media-stream",
            "--use-fake-device-for-media-stream",
        ]
    return p.chromium.launch(channel="msedge", headless=True, args=args)


def make_context(browser, viewport=None, reduced_motion=None, permissions=None):
    kwargs = {}
    if viewport:
        kwargs["viewport"] = viewport
    if reduced_motion:
        kwargs["reduced_motion"] = reduced_motion
    ctx = browser.new_context(**kwargs)
    if permissions is not None:
        ctx.grant_permissions(permissions, origin=BASE_URL)
    return ctx


def install_standard_api_mocks(page, state):
    """Route all /api/* calls to deterministic fake replies and log every request."""
    state.setdefault("calls", [])
    state.setdefault("q_num", 1)
    state.setdefault("delay_ms", 0)
    state.setdefault("notes_override", None)

    def handle(route):
        req = route.request
        path = req.url.split(BASE_URL, 1)[-1].split("?")[0]
        raw_body = req.post_data or ""
        state["calls"].append({"path": path, "method": req.method, "body": raw_body, "headers": dict(req.headers)})

        if state["delay_ms"]:
            time.sleep(state["delay_ms"] / 1000.0)

        if path == "/api/start":
            state["q_num"] = 1
            notes_text = state["notes_override"] or SAMPLE_NOTES
            if 'name="notes"' in raw_body:
                m = re.search(r'name="notes"\r?\n\r?\n(.*?)\r?\n--', raw_body, re.S)
                if m and m.group(1).strip():
                    notes_text = m.group(1).strip()
            body = {
                "session_id": "fake-session-1",
                "notes": notes_text,
                "topics": ["Setup and Hold", "Metastability", "Latch vs Flip-Flop"],
                "number": 1,
                "total": 6,
                "topic": "Setup and Hold",
                "action": "new_topic",
                "question": "What is hold time?",
                "audio": FAKE_WAV,
                "was_cut": False,
            }
            return route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

        if path == "/api/sample":
            state["q_num"] = 1
            body = {
                "session_id": "fake-sample-1",
                "notes": state["notes_override"] or SAMPLE_NOTES,
                "topics": ["Setup and Hold", "Metastability", "Latch vs Flip-Flop"],
                "number": 1,
                "total": 6,
                "topic": "Setup and Hold",
                "action": "new_topic",
                "question": "What is setup time?",
                "audio": FAKE_WAV,
            }
            return route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

        if path == "/api/answer":
            q = state["q_num"]
            score = 3 if q in (1, 3, 5) else 5
            body = {
                "transcript": f"Answer for question {q} in mixed language",
                "score": score,
                "correct_points": ["Minimum time data stays stable"],
                "partly_points": [],
                "missed_points": ["After active clock edge"] if score < 5 else [],
                "unsure_points": ["Clock edge polarity"] if q == 3 else [],
                "evidence_quote": "- Hold time is the minimum time data must stay stable after the active clock edge.",
                "spoken_feedback": f"{score} out of 5. Check hold window.",
                "interview_answer": "Hold time is the minimum time data must remain stable.",
                "added_point": "Hold time is the minimum time data must stay stable after the active clock edge." if score < 5 else "",
                "left_out_word": "minimum" if q == 2 else "",
                "feedback_audio": FAKE_WAV,
                "last_question": q >= 6,
            }
            return route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

        if path == "/api/next":
            if state["q_num"] >= 6:
                body = {
                    "done": True,
                    "report": {
                        "overall": 4.0,
                        "topics": [
                            {"name": "Setup and Hold", "score": 3.0},
                            {"name": "Metastability", "score": 5.0},
                            {"name": "Latch vs Flip-Flop", "score": 4.0},
                        ],
                        "weakest": [0, 2],
                    },
                }
                return route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

            state["q_num"] += 1
            q = state["q_num"]
            action = "followup" if q == 2 else ("harder" if q == 5 else "new_topic")
            topic = ["Setup and Hold", "Setup and Hold", "Metastability", "Metastability", "Latch vs Flip-Flop", "Latch vs Flip-Flop"][q - 1]
            body = {
                "done": False,
                "number": q,
                "total": 6,
                "topic": topic,
                "action": action,
                "question": f"Mock question {q} on {topic}?",
                "audio": FAKE_WAV,
            }
            return route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

        if path == "/api/translate-question":
            return route.fulfill(status=200, content_type="application/json", body=json.dumps({"text": "Hold time అంటే ఏమిటి?", "audio": FAKE_WAV}))

        if path == "/api/say-english":
            return route.fulfill(status=200, content_type="application/json", body=json.dumps({"audio": FAKE_WAV}))

        if path == "/api/practice":
            body = {
                "transcript": "Hold time is the minimum time data must stay stable after the active clock edge.",
                "points": [
                    {"text": "Minimum time data stays stable", "before": "covered", "after": "covered"},
                    {"text": "After active clock edge", "before": "missed", "after": "covered"},
                ],
            }
            return route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

        if path == "/api/practise-weak":
            state["q_num"] = 1
            body = {
                "session_id": "fake-weak-1",
                "notes": SAMPLE_NOTES,
                "topics": ["Setup and Hold", "Latch vs Flip-Flop"],
                "number": 1,
                "total": 4,
                "topic": "Setup and Hold",
                "action": "new_topic",
                "question": "Weak topic drill question 1?",
                "audio": FAKE_WAV,
            }
            return route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

        return route.continue_()

    page.route("**/api/**", handle)


def extract_multipart_field(body, name):
    m = re.search(rf'name="{re.escape(name)}"\r?\n\r?\n(.*?)\r?\n--', body, re.S)
    return m.group(1) if m else None


def test_part2_1_start_modes(browser):
    # 1a. Pasted notes
    ctx = make_context(browser, viewport={"width": 1280, "height": 800}, permissions=["microphone"])
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    state = {}
    install_standard_api_mocks(page, state)
    page.goto(BASE_URL, wait_until="networkidle")
    page.fill("#notes", SAMPLE_NOTES)
    page.click("#startButton")
    page.wait_for_selector("#viva:not([hidden])")
    assert "/api/start" in [c["path"] for c in state["calls"]]
    assert extract_multipart_field(state["calls"][-1]["body"], "notes") is not None
    record_result("Part2.1a Start with pasted notes", "PASSED", f"pageerrors={len(errors)}")
    ctx.close()

    # 1b. File input + remove button
    ctx = make_context(browser, viewport={"width": 1280, "height": 800})
    page = ctx.new_page()
    state = {}
    install_standard_api_mocks(page, state)
    page.goto(BASE_URL, wait_until="networkidle")
    page.set_input_files("#file", str(ROOT / "sample" / "notes.md"))
    assert page.locator("#fileName").inner_text() == "notes.md"
    assert page.locator("#pasteBox").is_hidden()
    page.click("#removeButton")
    assert page.locator("#fileName").is_hidden()
    assert not page.locator("#pasteBox").is_hidden()
    page.set_input_files("#file", str(ROOT / "sample" / "notes.md"))
    page.click("#startButton")
    page.wait_for_selector("#viva:not([hidden])")
    assert 'filename="notes.md"' in state["calls"][-1]["body"]
    record_result("Part2.1b Start with file upload & remove", "PASSED")
    ctx.close()

    # 1c. Dropped file onto #drop
    ctx = make_context(browser, viewport={"width": 1280, "height": 800})
    page = ctx.new_page()
    state = {}
    install_standard_api_mocks(page, state)
    page.goto(BASE_URL, wait_until="networkidle")
    page.evaluate("""() => {
      const dt = new DataTransfer();
      dt.items.add(new File(["Setup time is minimum time before clock edge."], "dropped_notes.txt", { type: "text/plain" }));
      const drop = document.getElementById("drop");
      drop.dispatchEvent(new DragEvent("dragover", { bubbles: true, cancelable: true, dataTransfer: dt }));
      drop.dispatchEvent(new DragEvent("drop", { bubbles: true, cancelable: true, dataTransfer: dt }));
    }""")
    assert page.locator("#fileName").inner_text() == "dropped_notes.txt"
    page.click("#startButton")
    page.wait_for_selector("#viva:not([hidden])")
    assert 'filename="dropped_notes.txt"' in state["calls"][-1]["body"]
    record_result("Part2.1c Start with dropped file", "PASSED")
    ctx.close()

    # 1d. Sample notes button
    ctx = make_context(browser, viewport={"width": 1280, "height": 800})
    page = ctx.new_page()
    state = {}
    install_standard_api_mocks(page, state)
    page.goto(BASE_URL, wait_until="networkidle")
    page.click("#sampleButton")
    page.wait_for_selector("#viva:not([hidden])")
    assert state["calls"][-1]["path"] == "/api/sample"
    record_result("Part2.1d Start with sample notes", "PASSED")
    ctx.close()


def test_part2_2_languages_and_reload(browser):
    ctx = make_context(browser, viewport={"width": 1280, "height": 800})
    page = ctx.new_page()
    state = {}
    install_standard_api_mocks(page, state)
    page.goto(BASE_URL, wait_until="networkidle")

    for lang in LANGUAGES:
        page.locator(f'label:has(input[name="language"][value="{lang}"])').click()
        assert page.locator("#example").get_attribute("lang") == lang
        page.reload(wait_until="networkidle")
        checked = page.locator('input[name="language"]:checked').get_attribute("value")
        assert checked == lang, f"Expected {lang} after reload, got {checked}"
        page.click("#sampleButton")
        page.wait_for_selector("#viva:not([hidden])")
        sent_lang = extract_multipart_field(state["calls"][-1]["body"], "language")
        assert sent_lang == lang, f"Expected sent language {lang}, got {sent_lang}"
        # Return to startBox
        page.once("dialog", lambda d: d.accept())
        page.click("#newButton")
        page.wait_for_selector("#startBox:not([hidden])")

    record_result("Part2.2 All 7 languages sent & saved across reload", "PASSED", ", ".join(LANGUAGES))
    ctx.close()


def test_part2_3_and_4_full_viva_and_practice(browser):
    ctx = make_context(browser, viewport={"width": 1280, "height": 800}, permissions=["microphone"])
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    state = {}
    install_standard_api_mocks(page, state)
    page.goto(BASE_URL, wait_until="networkidle")
    page.click("#sampleButton")
    page.wait_for_selector("#viva:not([hidden])")

    for q in range(1, 7):
        assert f"Question {q} of 6" in page.locator("#progress").inner_text()
        assert page.locator("#translated").is_hidden()
        if q == 1:
            assert page.locator("#translateButton").inner_text() == "Hear it in Telugu"
            page.click("#translateButton")
            page.wait_for_selector("#translated:visible")
            assert "అంటే" in page.locator("#translated").inner_text()
        # Use typed answer for speed, and verify recording/practice on Q1
        page.locator("#typeBox summary").click() if not page.locator("#typeBox").get_attribute("open") is not None else None
        page.fill("#typed", f"Setup and hold answer {q}")
        page.click("#typedButton")
        page.wait_for_selector("#resultBox:not([hidden])")

        # Check mark & proof line inside notes panel
        mark_count = page.locator("#notesText mark").count()
        assert mark_count == 1, f"Expected 1 highlighted <mark> in notes panel, got {mark_count}"
        assert "minimum time data must stay stable" in page.locator("#notesText mark").inner_text()
        assert page.locator("#notesBox").evaluate("e => e.open") is True

        assert page.locator("#tipBox").is_visible() == (q == 2)
        if q == 2:
            assert "minimum" in page.locator("#tipBox").inner_text()

        if q == 1:
            # Hear it
            page.click("#hearButton")
            page.wait_for_timeout(150)
            assert any(c["path"] == "/api/say-english" for c in state["calls"])
            src = page.locator("#englishAudio").get_attribute("src") or ""
            assert src.startswith("data:audio/wav;base64,")

            # Practise saying it (uses fake mic)
            page.click("#practiseButton")
            page.wait_for_selector("#stopButton:not([hidden])")
            page.wait_for_timeout(400)
            page.click("#stopButton")
            page.wait_for_selector("#practiceBox:not([hidden])")
            assert "covered before, covered now" in page.locator("#practicePoints").inner_text()

        page.click("#nextButton")
        if q < 6:
            page.wait_for_function(f"() => document.getElementById('progress').textContent.includes('Question {q + 1} of 6')")
        else:
            page.wait_for_selector("#reportBox:not([hidden])")

    assert page.locator("#overall").inner_text().startswith("4")
    assert "Setup and Hold" in page.locator("#weakest").inner_text()

    # Revision sheet: every question with its English answer, and it can be shared
    rows = page.locator("#revision li")
    assert rows.count() == 6
    assert "What is setup time?" in rows.nth(0).inner_text() and "3 / 5" in rows.nth(0).inner_text()
    assert "Hold time is the minimum time data must remain stable." in rows.nth(5).inner_text()
    page.evaluate("navigator.clipboard.writeText = async (text) => { window.copied = text; }")
    page.click("#shareButton")
    page.wait_for_function("window.copied")
    assert "6. Mock question 6" in page.evaluate("window.copied")
    assert "Copied" in page.locator("#shareStatus").inner_text()

    # Practise weak topics
    page.click("#weakButton")
    page.wait_for_selector("#viva:not([hidden])")
    assert page.evaluate("sheet.length") == 0  # the new round starts a new sheet
    assert any(c["path"] == "/api/practise-weak" for c in state["calls"])
    assert "Question 1 of 4" in page.locator("#progress").inner_text()

    # New viva: test dismiss confirm stays, then accept confirm returns
    dialogs = []
    def on_dialog_dismiss(d):
        dialogs.append(d.message)
        d.dismiss()
    page.once("dialog", on_dialog_dismiss)
    page.click("#newButton")
    assert len(dialogs) == 1
    assert not page.locator("#viva").is_hidden()

    # The VivaMitra name goes home, but asks first during a viva
    page.once("dialog", on_dialog_dismiss)
    page.click("#home")
    assert len(dialogs) == 2 and page.locator("#viva").is_visible()

    page.once("dialog", lambda d: d.accept())
    page.click("#home")
    page.wait_for_selector("#startBox:not([hidden])")
    assert not errors, f"JS errors: {errors}"

    record_result("Part2.3 & 2.4 Full 6-Q viva, highlight, report, Hear it, Practise, Weak topics, New viva", "PASSED")
    ctx.close()


def test_part2_5_fake_mic_countdown_stop_and_28s_autostop(browser):
    ctx = make_context(browser, viewport={"width": 1280, "height": 800}, permissions=["microphone"])
    page = ctx.new_page()
    state = {}
    install_standard_api_mocks(page, state)
    page.goto(BASE_URL, wait_until="networkidle")
    page.click("#sampleButton")
    page.wait_for_selector("#viva:not([hidden])")

    # Test countdown + manual stop
    page.click("#recordButton")
    page.wait_for_selector("#stopButton:not([hidden])")
    c1 = int(page.locator("#countdown").inner_text())
    assert c1 in (28, 27), f"Unexpected initial countdown {c1}"
    assert not page.locator("#wave").is_hidden()
    page.wait_for_timeout(1200)
    c2 = int(page.locator("#countdown").inner_text())
    assert c2 < c1, f"Countdown did not decrease: {c1} -> {c2}"
    page.click("#stopButton")
    page.wait_for_selector("#resultBox:not([hidden])")

    # Test automatic stop at 28 seconds (real timer wait ~29s so MediaRecorder fires naturally)
    page.click("#recordButton")
    page.wait_for_selector("#stopButton:not([hidden])")
    page.wait_for_selector("#stopButton", state="hidden", timeout=33000)
    page.wait_for_selector("#resultBox:not([hidden])", timeout=10000)
    answer_calls = [c for c in state["calls"] if c["path"] == "/api/answer"]
    assert len(answer_calls) == 2

    record_result("Part2.5 Fake mic countdown, Stop button & 28s auto-stop", "PASSED", f"c1={c1} -> c2={c2}, autostop ok")
    ctx.close()


def test_part2_6_errors(browser):
    # 6a. Microphone blocked
    ctx = make_context(browser, viewport={"width": 1280, "height": 800})
    page = ctx.new_page()
    state = {}
    install_standard_api_mocks(page, state)
    page.add_init_script("navigator.mediaDevices.getUserMedia = () => Promise.reject(new DOMException('Denied', 'NotAllowedError'));")
    page.goto(BASE_URL, wait_until="networkidle")
    page.click("#sampleButton")
    page.wait_for_selector("#viva:not([hidden])")
    page.click("#recordButton")
    page.wait_for_timeout(200)
    status_txt = page.locator("#status").inner_text()
    assert "cannot use the microphone" in status_txt
    assert "type your answer" in status_txt
    assert page.locator("#typeBox").evaluate("e => e.open") is True
    assert page.evaluate("document.activeElement.id") == "typed"
    record_result("Part2.6a Error: microphone blocked fallback", "PASSED")
    ctx.close()

    # 6b. Silent recording, empty/long answer, server down, daily limit reached
    ctx = make_context(browser, viewport={"width": 1280, "height": 800}, permissions=["microphone"])
    page = ctx.new_page()
    mode = {"case": "ok"}

    def err_route(route):
        path = route.request.url.split(BASE_URL, 1)[-1].split("?")[0]
        if mode["case"] == "down" and path.startswith("/api/"):
            return route.abort("failed")
        if mode["case"] == "limit" and path == "/api/sample":
            return route.fulfill(status=429, content_type="application/json",
                                 body=json.dumps({"detail": "Daily limit reached.", "demo": "https://example.com/demo"}))
        if path == "/api/sample":
            return route.fulfill(status=200, content_type="application/json", body=json.dumps({
                "session_id": "s-err", "notes": SAMPLE_NOTES, "topics": ["T1"],
                "number": 1, "total": 6, "topic": "T1", "action": "new_topic",
                "question": "Q1?", "audio": FAKE_WAV,
            }))
        if path == "/api/answer":
            if mode["case"] == "silent":
                return route.fulfill(status=400, content_type="application/json",
                                     body=json.dumps({"detail": "I could not hear an answer, so it was not marked. Please record again."}))
            if mode["case"] == "empty":
                return route.fulfill(status=400, content_type="application/json",
                                     body=json.dumps({"detail": "Please record or type an answer first."}))
            if mode["case"] == "long":
                return route.fulfill(status=400, content_type="application/json",
                                     body=json.dumps({"detail": "That answer is too long. Please make it shorter."}))
        return route.continue_()

    page.route("**/api/**", err_route)
    page.goto(BASE_URL, wait_until="networkidle")

    # Daily limit reached
    mode["case"] = "limit"
    page.click("#sampleButton")
    page.wait_for_timeout(150)
    assert "Daily limit reached." in page.locator("#status").inner_text()
    assert not page.locator("#demoBox").is_hidden()
    assert page.locator("#demoLink").get_attribute("href") == "https://example.com/demo"

    # Start ok
    mode["case"] = "ok"
    page.click("#sampleButton")
    page.wait_for_selector("#viva:not([hidden])")
    assert page.locator("#demoBox").is_hidden()

    # Silent recording
    mode["case"] = "silent"
    page.click("#recordButton")
    page.wait_for_timeout(300)
    page.click("#stopButton")
    page.wait_for_timeout(200)
    assert "could not hear an answer" in page.locator("#status").inner_text()
    assert not page.locator("#recordButton").is_disabled()

    # Empty typed answer
    mode["case"] = "empty"
    page.locator("#typeBox summary").click()
    page.fill("#typed", "")
    page.click("#typedButton")
    page.wait_for_timeout(150)
    assert "record or type an answer" in page.locator("#status").inner_text()

    # Very long typed answer (>1000 chars: check maxlength attribute + backend error simulation)
    assert page.locator("#typed").get_attribute("maxlength") == "1000"
    mode["case"] = "long"
    page.evaluate("document.getElementById('typed').value = 'a'.repeat(1200)")
    page.click("#typedButton")
    page.wait_for_timeout(150)
    assert "too long" in page.locator("#status").inner_text()

    # Server down
    mode["case"] = "down"
    page.click("#typedButton")
    page.wait_for_timeout(150)
    assert "Could not reach VivaMitra" in page.locator("#status").inner_text()
    assert not page.locator("#typedButton").is_disabled()

    record_result("Part2.6b Errors: silent, empty, very long, server down, daily limit", "PASSED")
    ctx.close()


def test_part2_7_double_clicks_and_reload(browser):
    ctx = make_context(browser, viewport={"width": 1280, "height": 800}, permissions=["microphone"])
    page = ctx.new_page()
    state = {"delay_ms": 250}
    install_standard_api_mocks(page, state)
    page.goto(BASE_URL, wait_until="networkidle")

    # Double-click sampleButton
    page.dblclick("#sampleButton")
    page.wait_for_selector("#viva:not([hidden])")
    assert sum(1 for c in state["calls"] if c["path"] == "/api/sample") == 1

    # Double-click typedButton
    page.locator("#typeBox summary").click()
    page.fill("#typed", "Setup time answer")
    page.dblclick("#typedButton")
    page.wait_for_selector("#resultBox:not([hidden])")
    assert sum(1 for c in state["calls"] if c["path"] == "/api/answer") == 1

    # Double-click hearButton
    page.dblclick("#hearButton")
    page.wait_for_timeout(400)
    assert sum(1 for c in state["calls"] if c["path"] == "/api/say-english") == 1

    # Double-click nextButton
    page.dblclick("#nextButton")
    page.wait_for_function("() => document.getElementById('progress').textContent.includes('Question 2 of 6')")
    assert sum(1 for c in state["calls"] if c["path"] == "/api/next") == 1

    # Reload mid-viva
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.reload(wait_until="networkidle")
    assert not page.locator("#startBox").is_hidden()
    assert page.locator("#viva").is_hidden()
    assert not errors

    # Double-click startButton with pasted notes
    page.fill("#notes", SAMPLE_NOTES)
    page.dblclick("#startButton")
    page.wait_for_selector("#viva:not([hidden])")
    assert sum(1 for c in state["calls"] if c["path"] == "/api/start") == 1

    # Note: double-clicking recordButton triggers 1st click -> disables recordButton immediately,
    # while stopButton starts hidden until media stream resolves, so 2nd click doesn't stop prematurely.
    page.click("#recordButton")
    page.wait_for_selector("#stopButton:not([hidden])")
    page.dblclick("#stopButton")
    page.wait_for_selector("#resultBox:not([hidden])")

    record_result("Part2.7 Double-clicks & mid-viva reload", "PASSED")
    ctx.close()


def test_part2_8_viewports(browser):
    viewports = [(375, 812), (768, 1024), (1280, 800)]
    issues = []

    def check_layout(page, label, w, h):
        info = page.evaluate("""() => {
          const docW = document.documentElement.scrollWidth;
          const winW = window.innerWidth;
          const overflow = docW > winW;
          const bad = [];
          for (const el of document.querySelectorAll('button:not([hidden]), a.button:not([hidden]), input, textarea, h1, h2, #progress, #question, #status')) {
            const st = getComputedStyle(el);
            if (st.display === 'none' || st.visibility === 'hidden') continue;
            if (el.closest('[hidden]')) continue;
            const r = el.getBoundingClientRect();
            if (r.width === 0 && r.height === 0) continue;
            if (r.right > winW + 1 || r.left < -1) {
              bad.push({ id: el.id || el.tagName, left: Math.round(r.left), right: Math.round(r.right), winW });
            }
          }
          return { docW, winW, overflow, bad };
        }""")
        if info["overflow"] or info["bad"]:
            shot = SHOTS / f"layout_{label}_{w}x{h}.png"
            page.screenshot(path=str(shot), full_page=True)
            issues.append(f"{label}@{w}x{h}: {info} (shot={shot.name})")

    for w, h in viewports:
        ctx = make_context(browser, viewport={"width": w, "height": h})
        page = ctx.new_page()
        state = {}
        install_standard_api_mocks(page, state)
        page.goto(BASE_URL, wait_until="networkidle")
        check_layout(page, "start", w, h)

        page.click("#sampleButton")
        page.wait_for_selector("#viva:not([hidden])")
        check_layout(page, "viva_q", w, h)

        page.locator("#typeBox summary").click()
        page.fill("#typed", "Setup time answer")
        page.click("#typedButton")
        page.wait_for_selector("#resultBox:not([hidden])")
        check_layout(page, "viva_mark", w, h)

        # Open notes on mobile/tablet too to ensure notes pane has no overflow
        if w <= 1000:
            page.locator("#notesBox summary").click()
            page.wait_for_timeout(100)
            check_layout(page, "viva_notes_open", w, h)

        for _ in range(5):
            page.click("#nextButton")
            page.wait_for_selector("#resultBox", state="hidden", timeout=3000)
            page.locator("#typeBox summary").click() if page.evaluate("!document.getElementById('typeBox').open") else None
            page.fill("#typed", "Answer")
            page.click("#typedButton")
            page.wait_for_selector("#resultBox:not([hidden])")
        page.click("#nextButton")
        page.wait_for_selector("#reportBox:not([hidden])")
        check_layout(page, "report", w, h)
        ctx.close()

    if issues:
        record_result("Part2.8 Viewports 375x812, 768x1024, 1280x800", "FAILED", " | ".join(issues))
    else:
        record_result("Part2.8 Viewports 375x812, 768x1024, 1280x800", "PASSED", "No horizontal overflow or cut-off controls")


def test_part2_9_a11y_keyboard_contrast_reduced_motion(browser):
    # 9a. Keyboard only + focus + labels + contrast
    ctx = make_context(browser, viewport={"width": 1280, "height": 800})
    page = ctx.new_page()
    state = {}
    install_standard_api_mocks(page, state)
    page.goto(BASE_URL, wait_until="networkidle")

    # Check labels for all interactive controls
    unlabeled = page.evaluate("""() => {
      const missing = [];
      for (const el of document.querySelectorAll('button, input, textarea, select')) {
        const text = (el.innerText || el.textContent || '').trim();
        const aria = (el.getAttribute('aria-label') || '').trim();
        const id = el.id;
        const lbl = id ? document.querySelector(`label[for="${id}"]`) : null;
        const parentLbl = el.closest('label');
        if (!text && !aria && !lbl && !parentLbl) missing.push(el.outerHTML.slice(0, 80));
      }
      return missing;
    }""")

    # Tab through start page and press Enter on sampleButton
    seen_focus = []
    for _ in range(16):
        page.keyboard.press("Tab")
        fid = page.evaluate("document.activeElement.id || document.activeElement.getAttribute('href') || document.activeElement.tagName")
        seen_focus.append(fid)
        if fid == "sampleButton":
            break
    has_focus_ring = page.evaluate("""() => {
      const el = document.activeElement;
      const st = getComputedStyle(el);
      return st.outlineStyle !== 'none' && st.outlineWidth !== '0px';
    }""")
    page.keyboard.press("Enter")
    page.wait_for_selector("#viva:not([hidden])")
    q_focused = page.evaluate("document.activeElement.id") == "question"

    # Compute WCAG contrast ratios for key text/background pairs on start & dark & viva
    contrast_results = page.evaluate("""() => {
      function parseRGB(str) {
        const m = str.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)(?:,\\s*([\\d.]+))?\\)/);
        if (!m) return null;
        return [Number(m[1]), Number(m[2]), Number(m[3]), m[4] !== undefined ? Number(m[4]) : 1];
      }
      function lum([r, g, b]) {
        const a = [r, g, b].map(v => {
          v /= 255;
          return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
        });
        return 0.2126 * a[0] + 0.7152 * a[1] + 0.0722 * a[2];
      }
      function ratio(fg, bg) {
        const l1 = lum(fg), l2 = lum(bg);
        return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
      }
      function effectiveBg(el) {
        let cur = el;
        while (cur) {
          const st = getComputedStyle(cur);
          const c = parseRGB(st.backgroundColor);
          if (c && c[3] > 0.85) return c;
          if (st.backgroundImage && st.backgroundImage.includes('rgb')) {
            const m = st.backgroundImage.match(/rgba?\\(\\d+,\\s*\\d+,\\s*\\d+(?:,\\s*[\\d.]+)?\\)/g);
            if (m && m.length) return parseRGB(m[0]);
          }
          cur = cur.parentElement;
        }
        return [252, 252, 251, 1];
      }
      const checks = [];
      const selectors = [
        ['hero_second', '.second'],
        ['hero_lead', '.lead'],
        ['soft_label', '.soft'],
        ['dark_li', '.dark li'],
        ['badge', '.badge'],
        ['main_btn', '.main'],
        ['nav_link', 'nav a'],
        ['lang_small', '#languages small'],
        ['marks_li', '#marks li'],
      ];
      for (const [name, sel] of selectors) {
        const el = document.querySelector(sel);
        if (!el) continue;
        const st = getComputedStyle(el);
        const fg = parseRGB(st.color);
        const bg = effectiveBg(el);
        const fontSize = parseFloat(st.fontSize);
        const bold = parseInt(st.fontWeight, 10) >= 700;
        const isLarge = fontSize >= 24 || (bold && fontSize >= 18.66);
        const r = fg ? ratio(fg, bg) : 0;
        checks.push({ name, ratio: Number(r.toFixed(2)), fontSize, isLarge, minReq: isLarge ? 3.0 : 4.5, pass: r >= (isLarge ? 3.0 : 4.5) });
      }
      return checks;
    }""")
    ctx.close()

    # 9b. Reduced motion
    ctx2 = make_context(browser, viewport={"width": 1280, "height": 800}, reduced_motion="reduce")
    page2 = ctx2.new_page()
    state2 = {}
    install_standard_api_mocks(page2, state2)
    page2.goto(BASE_URL, wait_until="networkidle")
    rm = page2.evaluate("""() => ({
      matches: matchMedia('(prefers-reduced-motion: reduce)').matches,
      anim: getComputedStyle(document.querySelector('.hero .word')).animationName,
      scroll: getComputedStyle(document.documentElement).scrollBehavior,
    })""")
    page2.click("#sampleButton")
    page2.wait_for_selector("#viva:not([hidden])")
    ctx2.close()

    bad_contrast = [c for c in contrast_results if not c["pass"]]
    details = f"unlabeled={unlabeled}, focus_ring={has_focus_ring}, q_focused={q_focused}, reduced_motion={rm}, contrast_fails={bad_contrast}"
    if unlabeled or not has_focus_ring or not q_focused or not rm["matches"] or rm["anim"] != "none" or bad_contrast:
        record_result("Part2.9 Accessibility (keyboard, focus, labels, contrast, reduced motion)", "FAILED", details)
    else:
        record_result("Part2.9 Accessibility (keyboard, focus, labels, contrast, reduced motion)", "PASSED", details)


def test_part4_browser_xss(browser):
    ctx = make_context(browser, viewport={"width": 1280, "height": 800})
    page = ctx.new_page()
    xss_line = '<script>window.__xss=1</script><img src=x onerror="window.__xss=2"> Setup time'
    state = {"notes_override": f"# Timing\n- {xss_line}\n- Hold time is after clock edge."}
    install_standard_api_mocks(page, state)

    # Override /api/answer to echo XSS payloads in transcript, points, quote, english, added_point
    def xss_route(route):
        path = route.request.url.split(BASE_URL, 1)[-1].split("?")[0]
        if path == "/api/answer":
            return route.fulfill(status=200, content_type="application/json", body=json.dumps({
                "transcript": '<script>window.__xss=3</script>answer',
                "score": 2,
                "correct_points": ['<img src=x onerror="window.__xss=4">'],
                "partly_points": [],
                "missed_points": ['<script>window.__xss=5</script>'],
                "unsure_points": [],
                "evidence_quote": f"- {xss_line}",
                "spoken_feedback": "2 out of 5.",
                "interview_answer": '<script>window.__xss=6</script>English.',
                "added_point": '<script>window.__xss=7</script>Added.',
                "feedback_audio": FAKE_WAV,
                "last_question": False,
            }))
        return route.fallback()

    page.route("**/api/**", xss_route)
    page.goto(BASE_URL, wait_until="networkidle")

    # Upload file with <script> in filename
    page.set_input_files("#file", {
        "name": '<script>window.__xss=8</script>.txt',
        "mimeType": "text/plain",
        "buffer": f"{xss_line}\nHold time is minimum time after clock edge.".encode(),
    })
    assert "<script>" in page.locator("#fileName").inner_text()
    page.click("#startButton")
    page.wait_for_selector("#viva:not([hidden])")
    page.locator("#typeBox summary").click()
    page.fill("#typed", '<script>window.__xss=9</script>')
    page.click("#typedButton")
    page.wait_for_selector("#resultBox:not([hidden])")

    xss_val = page.evaluate("window.__xss")
    assert xss_val is None, f"XSS executed! window.__xss={xss_val}"
    assert "<script>" in page.locator("#transcript").inner_text()
    assert "<script>" in page.locator("#evidence").inner_text()
    assert "<script>" in page.locator("#notesText").inner_text()
    record_result("Part4 Browser XSS (notes, answers, filenames as plain text)", "PASSED")
    ctx.close()


def main():
    with sync_playwright() as p:
        browser = new_browser(p, fake_mic=True)
        tests = [
            ("Part2.1", test_part2_1_start_modes),
            ("Part2.2", test_part2_2_languages_and_reload),
            ("Part2.3-4", test_part2_3_and_4_full_viva_and_practice),
            ("Part2.5", test_part2_5_fake_mic_countdown_stop_and_28s_autostop),
            ("Part2.6", test_part2_6_errors),
            ("Part2.7", test_part2_7_double_clicks_and_reload),
            ("Part2.8", test_part2_8_viewports),
            ("Part2.9", test_part2_9_a11y_keyboard_contrast_reduced_motion),
            ("Part4.XSS", test_part4_browser_xss),
        ]
        try:
            for label, fn in tests:
                try:
                    fn(browser)
                except Exception as exc:
                    record_result(label, "FAILED", f"{type(exc).__name__}: {exc}")
        finally:
            browser.close()

    out = Path(__file__).resolve().parent / "e2e_results.json"
    out.write_text(json.dumps(RESULTS, indent=2), encoding="utf-8")
    failed = [r for r in RESULTS if r["status"] == "FAILED"]
    print(f"\nSUMMARY: {len(RESULTS) - len(failed)}/{len(RESULTS)} passed, {len(failed)} failed")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
