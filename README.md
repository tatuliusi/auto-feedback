# auto-feedback

Automated homework feedback for Skillwill Python course. Opens each student's submission in the browser, captures it (screenshot or download), sends to Gemini for Georgian verbal feedback, and pastes it into the comment field — one student at a time.

## How it works

For each student on the assignment page:

1. **Click** their submission
2. **Capture** — if PDF/image opens in browser, screenshot it. If Word doc triggers a download, grab the file and convert to PDF.
3. **Grade** — send to Gemini Flash, which reads the Colab screenshots and writes verbal feedback in Georgian
4. **Review** — you see the feedback in your terminal. Approve, edit, or skip.
5. **Paste** — the tool fills the comment field and submits
6. **Next student**

No batch download, no file naming issues, no student-file matching.

## Setup

### 1. Install

```bash
cd auto-feedback
python -m venv .venv
source .venv/bin/activate
pip install -e .
playwright install chromium
```

LibreOffice is needed for Word doc conversion (only if students submit `.docx`):

```bash
sudo apt install libreoffice-core
```

### 2. Get a Gemini API key

1. Go to [Google AI Studio](https://aistudio.google.com/apikey)
2. Click "Create API Key"
3. Copy the key

```bash
export GEMINI_API_KEY="your-key-here"
```

Cost: ~$0.001-0.005 per student. For 35 students that's ~$0.05-0.15 per assignment.

### 3. Save browser session

```bash
autofb login
```

Opens a browser. Log into admin.skillwill.com, then press Enter in terminal. Session saved to `auth.json` (gitignored).

### 4. Customize selectors

The browser automation uses placeholder CSS selectors. Record your platform's actual ones:

```bash
playwright codegen --load-storage auth.json admin.skillwill.com
```

Click through: assignment page → student list → open a submission → find the comment field. Copy the selectors into `src/auto_feedback/browser.py` replacing the `[data-*]` placeholders.

## Usage

### Full flow (one student at a time)

```bash
autofb run "https://admin.skillwill.com/assignments/123" \
    --homework ../tatia-skillwill-pda/practicals/module-01/homework/week-01-profile-card.md
```

For each student you'll see the generated feedback and can:
- **Enter** — approve and paste
- **e** — edit in your text editor first
- **s** — skip this student
- **q** — quit

### Test grading on a single PDF (no browser)

```bash
autofb grade-file student.pdf \
    --homework ../tatia-skillwill-pda/practicals/module-01/homework/week-01-profile-card.md
```

## File structure

```
auto-feedback/
├── src/auto_feedback/
│   ├── cli.py        # Click CLI — run, login, grade-file
│   ├── config.py     # Paths and env vars
│   ├── grader.py     # Gemini API — screenshot and PDF grading
│   └── browser.py    # Playwright — per-student loop with capture
├── prompts/
│   └── grade.txt     # Georgian feedback prompt template
├── auth.json         # Saved browser session (gitignored)
└── .env              # API key (gitignored)
```
