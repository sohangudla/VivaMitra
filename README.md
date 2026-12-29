# VivaMitra

**You know the answer. Now say it in English.**

VivaMitra is a voice viva coach for engineering students who think in their own language but have to answer in English.
It asks questions from your own notes, listens to your answer in your language mixed with English, marks what you know, and then teaches you to say it in English.

**[Try it live: vivamitra.onrender.com](https://vivamitra.onrender.com)** (after a quiet spell, the first visit can take about a minute)

[![Watch the demo](docs/demo-poster.jpg)](https://cdn.jsdelivr.net/gh/sohangudla/VivaMitra@d029d6c/docs/demo.mp4)

**[Watch the demo video](https://cdn.jsdelivr.net/gh/sohangudla/VivaMitra@d029d6c/docs/demo.mp4)** (1 min 48 s, the real app)

Built for the Sarvam Year-End Hackathon 2026. Track: **Learn a New Skill**.

## Try it in one minute

1. Open the [live app](https://vivamitra.onrender.com) and pick your language. No sign-up is needed.
2. Start with the sample notes. They cover digital electronics.
3. Listen to the question, then answer aloud in your own language mixed with English. No microphone? Type your answer instead.
4. Look at the proof line under your marks. It comes word for word from the notes.

Try a half right answer too. The app should tell you which part was missing.

## Why

Many students know the answer in a viva but freeze when they have to say it in English. A coach that only listens in English cannot tell "does not know it" from "cannot say it yet". VivaMitra separates the two.

## How it works

1. **Add your notes.** Paste them, or upload a PDF, photo, Word, PowerPoint, Excel or text file.
2. **Listen.** The examiner asks 6 spoken questions, one at a time.
3. **Answer aloud** in your language mixed with English. You can also type.
4. **See your marks.** Each needed point is marked right, partly right, missed or not sure, next to the line in your notes that proves it.
5. **Say it in English.** Hear a clear English version of your answer, then practise saying it.
6. **Work on weak topics.** The report shows your two weakest topics and gives you a short extra round on them.
7. **Keep your revision sheet.** The report lists every question with its English answer. One tap shares it to WhatsApp or copies it, so you can revise before the real viva.

A low score brings a simpler follow-up question. Full marks bring a harder one.

![A marked answer, with the proof highlighted in the notes](docs/result.png)

## Languages

Telugu, Hindi, Tamil, Kannada, Malayalam, Marathi and Bengali, each mixed with English.

## What each Sarvam product does

| Product | Its job |
|---|---|
| **Saaras v4** | Turns mixed-language speech into text |
| **Sarvam 105B** | Finds the topics, writes the questions and the English answer |
| **Sarvam Prism** | Decides whether each point was said correctly, and picks the line that proves it |
| **Bulbul v4 Flash** | Speaks as the examiner |
| **Mayura** | Puts the question in your own language when you tap "Hear it in Telugu" (or your language) |
| **Document AI** | Reads PDFs, photos, Word files and slides |

```mermaid
flowchart LR
  N[Your notes] --> D[Document AI] --> Q[Sarvam 105B writes a question]
  Q --> B[Bulbul speaks it] --> A[You answer aloud] --> S[Saaras writes it down]
  S --> P[Prism marks each point] --> E[Marks, proof and the English answer]
  E --> Q
```

## Run it yourself

You need Python 3.11 and a [Sarvam API key](https://dashboard.sarvam.ai).

```
git clone https://github.com/sohangudla/VivaMitra.git
cd VivaMitra
pip install -r requirements.txt
```

Make a file called `.env` in the project folder with your key:

```
SARVAM_API_KEY=your_key_here
```

Start it, then open http://localhost:8000 and choose **Try with sample notes**:

```
python -m uvicorn main:app
```

The key stays on the server and is never sent to the browser. `.env` is ignored by Git.

To change the 3D start page, edit `web/src/`, then run `npm install` and `npm run build` inside `web/`.

## Tests

```
python -m pytest tests/test_app.py
```

These 111 tests use saved replies, so they need no key and cost nothing.
The 9 browser tests need Playwright and Microsoft Edge. Start the app on port 8020, then run them in a second window:

```
python -m uvicorn main:app --port 8020
python tests/e2e/test_e2e_playwright.py
```

They use made-up replies, so they cost nothing either. All results are in [QA_REPORT.md](QA_REPORT.md).

## Tried by someone new

On 27 December we gave the app to a person who had never seen it, on their own iPhone, and watched the recording. They answered two questions by voice and went from 3 out of 5 to 5 out of 5. They also showed us two problems that our own tests had missed:

| What went wrong | What we changed |
|---|---|
| The question stayed silent for 8 seconds, because an iPhone blocks sound that starts by itself | The first tap now unlocks the voice |
| A half right answer was told "You did not explain this correctly" | It now says "You said only part of this" |

While testing as a first-time visitor, we also found that a silent recording was marked 0 out of 5. The app now asks you to record again. We have not yet checked the iPhone change on a real iPhone.

On 28 December another builder in the hackathon tried it in Telugu and English. They liked the proof line and the English answer. They also noticed that an answer without the word "maximum" still got full marks. The mark was fair, but the student should know. So after a full-marks answer, the app now points out if "maximum" or "minimum" was left out. This tip never changes the mark, and it only looks for those two words.

A second builder tried it the same day with their own PDF and pasted notes. The limit of 3 vivas a day stopped them too early, so it is now 10. "Next question" also failed once, so the app now tries more times before giving up.

They also found that Malayalam notes did not stay in Malayalam. We were reading every file with the English setting. Now notes in an Indian language are read again without it, and the proof line comes from the original notes. You can also hear each question in your own language, questions use new lines of the notes first, and the VivaMitra name takes you home.

## Marking checks so far

An answer that leaves out part of a point now gets half marks for it. We added this after finding that such answers sometimes got full marks.

- On 46 answers we wrote and labelled ourselves, 43 were marked as expected. Before the change it was 35. No wrong answer got credit. We used these same answers to choose the change, so new answers may do worse.
- An earlier test of the old marking, on 83 points in all 7 languages, marked 81 as expected.

On 28 December we ran a third check on 20 new answers, in English and in Telugu mixed with English. Each one was marked before the app saw it.

| Result | Answers |
|---|---|
| Same mark as the checker | 13 of 20 |
| Within 1 mark | 18 of 20 |
| Proof was the expected line of the notes | 20 of 20 |

The two misses were both answers that gave only one of two points. One got 5 where the checker gave 3, and the other got 1 where the checker gave 3.

**The checker was an AI (Claude), not a teacher.** The same AI helped build this app, so this is not an independent test. All the answers in these checks were made up, not from real students. You can see every mark in [accuracy/results.csv](accuracy/results.csv), or put your own marks in `accuracy/marking_sheet.csv` and run `python accuracy_test.py`.

## Known limits

- Marks come from AI and can be wrong. The proof line is there so you can check.
- Part of an answer can still be judged too kindly or too strictly, above all when one point holds several facts.
- Speech recognition sometimes adds a technical word that was not said.
- Questions and marked points are in English, even when the notes are in an Indian language. For long notes like that (over 100 lines), the app may not find the right proof line.
- Telugu or other languages typed in English letters are sometimes marked "not sure".
- Everything is kept in memory: no accounts, no database, and a restart ends all vivas. The free host can restart at any time, and it sleeps after 15 quiet minutes.
- Each visitor can start 10 vivas a day, to protect the credits. Change this with `VIVAS_PER_VISITOR`. The whole app stops for the day after about Rs 100 of credits (`RUPEES_PER_DAY`).

## The code

| File | What it does |
|---|---|
| `main.py` | The web server |
| `examiner.py` | Questions, marking and the report |
| `sarvam_client.py` | Every call to Sarvam |
| `notes_file.py` | Reads uploaded files |
| `limits.py` | Daily limits on vivas, pages and spending |
| `render.yaml` | How to run it online on Render |
| `static/` | The page |
| `web/` | The 3D start page (Three.js, GSAP, Lenis and shaders). It is already built into `static/story.js` |
| `accuracy_test.py` | Compares the app's marks with a checker's marks on 20 answers |
| `tests/` | Automatic tests |

## Built with AI help

AI coding tools (Claude Code and Antigravity) were used to write and test this project. The demo video is a recording of the real app. The student's voice in it is AI-generated, and the waiting time is shortened.
