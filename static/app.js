// Runs the page: starts vivas, records answers and shows the results.
// The movement is in motion.js and style.css.

const MAX_SECONDS = 28;
const el = (id) => document.getElementById(id);
let sessionId = null;
let notes = "";
let marks = [];   // the score of each question, or null if it is not marked yet
let sheet = [];   // each question with its English answer, for the report
let current = 0;  // the question on screen, counted from 0
let recorder = null;

// ---- Talking to our own server ----

async function send(url, fields) {
  const form = new FormData();
  for (const [name, value] of Object.entries(fields)) form.append(name, value);
  let response;
  try {
    response = await fetch(url, { method: "POST", body: form });
  } catch {
    throw new Error("Could not reach VivaMitra. Check your internet, then try again.");
  }
  const data = await response.json().catch(() => ({}));
  el("demoBox").hidden = !data.demo; // only sent when a daily limit is reached
  if (data.demo) el("demoLink").href = data.demo;
  if (!response.ok) {
    throw new Error(typeof data.detail === "string" ? data.detail : "Something went wrong.");
  }
  return data;
}

// ---- Small helpers for the page ----

// Only these buttons can be clicked. All the others are locked.
// With no names, the app is working, so the spinner turns.
function allow(...names) {
  document.body.classList.toggle("busy", !names.length);
  for (const button of document.querySelectorAll("button")) {
    button.disabled = !names.includes(button.id);
  }
}
const allowStart = () => allow("startButton", "sampleButton", "removeButton", "weakButton", "newButton", "shareButton");
const allowAnswer = () => allow("newButton", "replayQuestion", "translateButton", "recordButton", "typedButton");
function allowAfterMark() {
  allow("newButton", "replayQuestion", "translateButton", "recordButton", "typedButton", "replayFeedback", "nextButton", "hearButton", "practiseButton");
}

// Show one screen, and bring the message line with it.
function showScreen(name) {
  for (const id of ["startBox", "viva", "reportBox"]) el(id).hidden = id !== name;
  el(name).querySelector(".messageSlot").append(el("messages"));
  el("newButton").hidden = name === "startBox";
  el("nav").hidden = name !== "startBox";
  scrollTo(0, 0);
}

function showList(list, items) {
  list.replaceChildren(...items.map((text) => {
    const item = document.createElement("li");
    item.textContent = text; // plain text, so nothing can run as code
    return item;
  }));
}

function silence() {
  for (const audio of document.querySelectorAll("audio")) audio.pause();
}
function play(audio, sound) {
  silence();
  if (sound) audio.src = "data:audio/wav;base64," + sound;
  replay(audio); // if the browser blocks it, the "Hear" button still works
}
function replay(audio) {
  silence();
  audio.currentTime = 0;
  audio.play().catch(() => {});
}
// An iPhone only lets a sound start by itself if a tap has played that player
// before. So the first tap plays a very short silence in each of them.
const QUIET = "data:audio/wav;base64,UklGRnQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YVAAAACAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgA==";
document.addEventListener("click", () => {
  for (const audio of document.querySelectorAll("audio")) {
    if (audio.src) continue;
    audio.src = QUIET;
    audio.play().catch(() => {});
  }
}, { once: true, capture: true });
el("replayQuestion").onclick = () => replay(el("questionAudio"));
el("replayFeedback").onclick = () => replay(el("feedbackAudio"));

// ---- Notes ----

// Remove the "#" of a heading or the "-" of a list item.
const clean = (line) => line.replace(/^\s*(#+|[-*•])\s+/, "");

// Show the notes line by line, with the supporting line highlighted.
function showNotes(quote) {
  const wanted = quote ? clean(quote) : null;
  let mark = null;
  el("notesText").replaceChildren(...notes.split("\n").filter((line) => line.trim()).map((line) => {
    const row = document.createElement("p");
    const text = clean(line);
    if (/^\s*#/.test(line)) row.className = "heading";
    else if (text !== line) row.className = "item";
    const start = wanted && !mark ? text.indexOf(wanted) : -1;
    if (start < 0) {
      row.textContent = text;
    } else {
      mark = document.createElement("mark");
      mark.textContent = wanted;
      row.append(text.slice(0, start), mark, text.slice(start + wanted.length));
    }
    return row;
  }));
  scrollNotes();
}
// Bring the highlighted line into view. Only the notes move, not the whole page.
function scrollNotes() {
  const box = el("notesText");
  const mark = box.querySelector("mark");
  box.scrollTo({ top: mark ? mark.offsetTop - box.clientHeight / 3 : 0 });
}
el("notesBox").ontoggle = scrollNotes;

// ---- Language ----

// The same answer in each language, for the example on the start page.
const EXAMPLES = {
  "te-IN": "Setup time అంటే clock edge కి ముందు data stable గా ఉండాల్సిన minimum time.",
  "hi-IN": "Setup time मतलब clock edge से पहले data को stable रहने के लिए ज़रूरी minimum time.",
  "ta-IN": "Setup time என்றால் clock edge க்கு முன்னாடி data stable ஆக இருக்க வேண்டிய minimum time.",
  "kn-IN": "Setup time ಅಂದರೆ clock edge ಗಿಂತ ಮುಂಚೆ data stable ಆಗಿ ಇರಬೇಕಾದ minimum time.",
  "ml-IN": "Setup time എന്നാൽ clock edge ന് മുമ്പ് data stable ആയി ഇരിക്കേണ്ട minimum time.",
  "mr-IN": "Setup time म्हणजे clock edge च्या आधी data stable राहण्यासाठी लागणारा minimum time.",
  "bn-IN": "Setup time মানে clock edge এর আগে data stable থাকার জন্য দরকারি minimum time.",
};
const LANGUAGE = "vivamitra-language"; // the choice is remembered in this browser
const chosen = () => document.querySelector("[name=language]:checked");

function showLanguage() {
  el("example").textContent = EXAMPLES[chosen().value];
  el("example").lang = chosen().value;
}
el("languages").onchange = () => {
  showLanguage();
  try { localStorage.setItem(LANGUAGE, chosen().value); } catch {} // it still works without saving
};
try {
  const saved = document.querySelector(`[name=language][value="${localStorage.getItem(LANGUAGE)}"]`);
  if (saved) saved.checked = true;
} catch {}
showLanguage();

// ---- Start ----

function showFile() {
  const file = el("file").files[0];
  el("fileName").textContent = file ? file.name : "";
  el("fileName").hidden = el("removeButton").hidden = !file;
  el("fileLabel").hidden = Boolean(file);
  el("pasteBox").hidden = Boolean(file);
}
el("file").onchange = showFile;
el("removeButton").onclick = () => { el("file").value = ""; showFile(); };
el("drop").ondragover = (event) => { event.preventDefault(); el("drop").classList.add("over"); };
el("drop").ondragleave = () => el("drop").classList.remove("over");
el("drop").ondrop = (event) => {
  event.preventDefault();
  el("drop").classList.remove("over");
  if (event.dataTransfer.files.length) el("file").files = event.dataTransfer.files;
  showFile();
};

async function start(url, fields, message) {
  allow();
  silence();
  el("status").textContent = message;
  try {
    const data = await send(url, fields);
    await changeScreen(() => openViva(data));
  } catch (error) {
    el("status").textContent = error.message;
    el("status").scrollIntoView({ block: "nearest" }); // on a phone it can be off the screen
    allowStart();
  }
}
el("startButton").onclick = () => {
  const file = el("file").files[0];
  const language = chosen().value;
  if (file) start("/api/start", { file, language }, "Reading your file. A long one can take a few minutes...");
  else start("/api/start", { notes: el("notes").value, language }, "Preparing your viva...");
};
el("sampleButton").onclick = () => start("/api/sample", { language: chosen().value }, "Opening the sample notes...");
el("weakButton").onclick = () =>
  start("/api/practise-weak", { session_id: sessionId }, "Preparing your practice...");

const mayLeave = () => el("viva").hidden || confirm("Leave this viva? You will not get a report for it.");
el("home").onclick = (event) => { if (!mayLeave()) event.preventDefault(); };
el("newButton").onclick = () => {
  if (!mayLeave()) return;
  silence();
  el("status").textContent = "";
  changeScreen(() => {
    showScreen("startBox");
    allowStart();
  });
};

function openViva(data) {
  sessionId = data.session_id;
  notes = data.notes;
  marks = Array(data.total).fill(null);
  sheet = [];
  el("topics").textContent = data.topics.join(", ");
  showQuestion(data);
  if (data.was_cut) el("status").textContent += " Your file was very long, so I used only the first part.";
}

// ---- Questions ----

function showMarks() {
  el("marks").replaceChildren();
  marks.forEach((mark, i) => {
    const item = add(el("marks"), "li");
    add(item, "span", "Question ");
    item.append(i + 1);
    if (mark !== null) add(item, "b", mark + "/5");
    item.classList.toggle("now", i === current);
    if (i === current) item.setAttribute("aria-current", "step");
  });
}

function showRecorder(title, hint) {
  el("recorderTitle").textContent = title;
  el("recorderHint").textContent = hint;
}

function showQuestion(data) {
  const kind = { followup: " (follow-up)", harder: " (harder)" }[data.action] || "";
  current = data.number - 1;
  showScreen("viva");
  showMarks();
  el("progress").textContent = `Question ${data.number} of ${data.total}: ${data.topic}${kind}`;
  el("question").textContent = data.question;
  el("resultBox").hidden = el("nextBar").hidden = true;
  el("typed").value = "";
  el("notesBox").open = false;
  showRecorder("Record your answer", `Speak in ${chosen().dataset.name}, English or both. Up to 28 seconds.`);
  showNotes(null);
  el("replayQuestion").hidden = !data.audio;
  el("translated").hidden = true;
  el("translateButton").textContent = `Hear it in ${chosen().dataset.name}`;
  if (data.audio) play(el("questionAudio"), data.audio);
  el("status").textContent = data.audio ? "" : "The voice is not available, so please read the question.";
  allowAnswer();
  el("question").focus({ preventScroll: true });
}

// The question in the student's own language. The server keeps it, so pressing again is free.
el("translateButton").onclick = async () => {
  const goBack = el("resultBox").hidden ? allowAnswer : allowAfterMark;
  allow();
  silence();
  el("status").textContent = `Putting the question in ${chosen().dataset.name}...`;
  try {
    const data = await send("/api/translate-question", { session_id: sessionId });
    el("translated").textContent = data.text;
    el("translated").lang = chosen().value;
    el("translated").hidden = false;
    el("status").textContent = "";
    if (data.audio) play(el("questionAudio"), data.audio);
  } catch (error) {
    el("status").textContent = error.message;
  }
  goBack();
};

el("nextButton").onclick = async () => {
  allow();
  silence();
  const wording = el("nextButton").textContent;
  el("nextButton").textContent = "Please wait...";
  try {
    const data = await send("/api/next", { session_id: sessionId });
    await changeScreen(() => {
      if (!data.done) return showQuestion(data);
      showReport(data.report);
      allowStart();
    });
  } catch (error) {
    el("nextButton").textContent = wording;
    el("status").textContent = error.message;
    el("status").scrollIntoView({ block: "center" });
    allowAfterMark();
  }
};

// ---- Report ----

// Each topic's last score stays in this browser only.
const SCORES = "vivamitra-topic-scores";
function loadScores() {
  try {
    return new Map(JSON.parse(localStorage.getItem(SCORES)) || []);
  } catch {
    return new Map(); // storage is blocked or damaged, so go on without it
  }
}
function saveScores(scores) {
  try {
    localStorage.setItem(SCORES, JSON.stringify([...scores]));
  } catch {} // the report still works without saving
}

function add(parent, tag, text = "", className = "") {
  const item = document.createElement(tag);
  item.textContent = text;
  item.className = className;
  parent.append(item);
  return item;
}

function showReport(report) {
  const saved = loadScores();
  el("overall").replaceChildren();
  add(el("overall"), "b", report.overall);
  el("overall").style.setProperty("--part", report.overall * 20 + "%");
  el("topicScores").replaceChildren();
  for (const { name, score } of report.topics) {
    const row = add(el("topicScores"), "div", "", "topic");
    add(row, "span", name);
    add(row, "b", score === null ? "Not asked" : `${score} / 5`);
    if (score !== null) {
      add(add(row, "div", "", "bar"), "div").style.width = score * 20 + "%";
      if (saved.has(name)) add(row, "span", `Last time: ${saved.get(name)} / 5`, "soft");
      saved.set(name, score);
    }
  }
  saveScores(saved);

  showSheet();
  showList(el("weakest"), report.weakest.map((number) => report.topics[number].name));
  el("weakBox").hidden = !report.weakest.length;
  el("noWeak").hidden = report.weakest.length > 0;
  el("status").textContent = "";
  showScreen("reportBox");
}

// ---- Revision sheet ----

function showSheet() {
  el("revision").replaceChildren();
  for (const { question, score, answer } of sheet) {
    const row = add(el("revision"), "li");
    add(row, "b", question);
    add(row, "span", `${score} / 5`, "soft");
    add(row, "p", answer);
  }
  el("shareStatus").textContent = "";
}

// On a phone this opens the share menu (WhatsApp, Notes...). Otherwise it copies.
el("shareButton").onclick = async () => {
  const lines = sheet.map(({ question, answer }, i) => `${i + 1}. ${question}\n${answer}`);
  const text = ["My VivaMitra revision sheet", ...lines].join("\n\n");
  try {
    if (navigator.share && matchMedia("(pointer: coarse)").matches) {
      await navigator.share({ text });
    } else {
      await navigator.clipboard.writeText(text);
      el("shareStatus").textContent = "Copied. Paste it anywhere.";
    }
  } catch (error) {
    if (error.name !== "AbortError") el("shareStatus").textContent = "Could not share it. Please select the text and copy it.";
  }
};

// ---- Recording ----

// Record up to 28 seconds, then give the recording to `whenDone`.
async function record(whenDone, whenBlocked) {
  allow();
  silence();
  el("status").textContent = "";
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch {
    el("status").textContent = "I cannot use the microphone. Allow it in the browser's address bar, then try again. If you opened this link inside another app, open it in Chrome or Safari.";
    return whenBlocked();
  }

  const stopWave = showWave(stream, el("wave"));
  const pieces = [];
  let secondsLeft = MAX_SECONDS;
  const showTime = () => {
    el("countdown").textContent = secondsLeft;
    el("stopButton").style.setProperty("--left", (100 * secondsLeft) / MAX_SECONDS + "%");
  };
  const timer = setInterval(() => {
    secondsLeft -= 1;
    showTime();
    if (secondsLeft <= 0) stopRecording();
  }, 1000);

  recorder = new MediaRecorder(stream);
  recorder.ondataavailable = (event) => pieces.push(event.data);
  recorder.onstop = () => {
    clearInterval(timer);
    stopWave();
    stream.getTracks().forEach((track) => track.stop()); // switch the microphone off
    el("stopButton").hidden = true;
    el("recordButton").hidden = false;
    showRecorder("Record again", "If the app heard you wrong, answer again.");
    allow();
    whenDone(new Blob(pieces, { type: recorder.mimeType }));
  };
  recorder.start();
  showTime();
  showRecorder("Listening...", "Press the button when you have finished.");
  el("recordButton").hidden = true;
  el("stopButton").hidden = false;
  allow("stopButton");
  el("stopButton").focus({ preventScroll: true });
  el("stopButton").scrollIntoView({ block: "center" });
}

function stopRecording() {
  if (recorder && recorder.state === "recording") recorder.stop();
}
el("stopButton").onclick = stopRecording;

// ---- Answering ----

// If something fails, an answer that was already marked stays on the page.
const goBack = () => (el("resultBox").hidden ? allowAnswer() : allowAfterMark());

// `answer` is { audio } or { text }.
async function submit(answer) {
  allow();
  silence();
  el("status").textContent = "Marking your answer...";
  try {
    showMark(await send("/api/answer", { session_id: sessionId, ...answer }));
    allowAfterMark();
  } catch (error) {
    el("status").textContent = error.message;
    goBack();
  }
}
el("typedButton").onclick = () => submit({ text: el("typed").value });
el("recordButton").onclick = () => record((audio) => submit({ audio }), () => {
  el("status").textContent += " You can also type your answer.";
  goBack();
  el("typeBox").open = true;
  el("typed").focus();
});

function showMark(data) {
  marks[current] = data.score;
  // The English answer, then the line from the notes that was missing.
  const answer = [data.interview_answer, data.added_point.replace(/^\/\/\s*/, "")].filter(Boolean).join(" ");
  sheet[current] = { question: el("question").textContent, score: data.score, answer };
  showMarks();
  el("score").replaceChildren();
  add(el("score"), "b", data.score);
  el("score").append("out of 5");
  el("score").style.setProperty("--part", data.score * 20 + "%");
  el("transcript").textContent = data.transcript;
  el("feedback").textContent = data.spoken_feedback.replace(/^\d out of 5\. /, "");
  for (const [name, points] of [["correct", data.correct_points], ["partly", data.partly_points], ["missed", data.missed_points], ["unsure", data.unsure_points]]) {
    showList(el(name), points);
    el(name + "Box").hidden = !points.length;
  }
  el("evidence").textContent = data.evidence_quote ? clean(data.evidence_quote) : "No supporting line found";
  el("tipWord").textContent = data.left_out_word;
  el("tipBox").hidden = !data.left_out_word;

  el("english").textContent = data.interview_answer;
  el("addedText").textContent = data.added_point;
  el("added").hidden = !data.added_point;
  el("englishBox").hidden = !data.interview_answer && !data.added_point;
  el("practiceBox").hidden = true;

  el("nextButton").textContent = data.last_question ? "Finish and see report" : "Next question";
  el("status").textContent = "";
  showRecorder("Record again", "If the app heard you wrong, answer again.");
  el("resultBox").hidden = el("nextBar").hidden = false;
  showNotes(data.evidence_quote);
  el("notesBox").open = innerWidth > 1000; // on a phone the notes are below, so leave them closed
  el("replayFeedback").hidden = !data.feedback_audio;
  if (data.feedback_audio) play(el("feedbackAudio"), data.feedback_audio);
  el("resultBox").scrollIntoView({ behavior: "smooth", block: "start" });
}

// ---- Say it in English ----

el("hearButton").onclick = async () => {
  allow();
  try {
    play(el("englishAudio"), (await send("/api/say-english", { session_id: sessionId })).audio);
  } catch (error) {
    el("status").textContent = error.message;
  }
  allowAfterMark();
};

el("practiseButton").onclick = () => {
  record(async (audio) => {
    el("status").textContent = "Checking your practice...";
    try {
      const data = await send("/api/practice", { session_id: sessionId, audio });
      el("practiceTranscript").textContent = data.transcript;
      showList(el("practicePoints"), data.points.map((point) =>
        `${point.text}: ${point.before} before, ${point.after} now`));
      el("practiceBox").hidden = false;
      el("status").textContent = "Practice checked. Your score has not changed.";
      el("practiceBox").scrollIntoView({ behavior: "smooth", block: "center" });
    } catch (error) {
      el("status").textContent = error.message;
    }
    allowAfterMark();
  }, allowAfterMark);
};

allowStart();
