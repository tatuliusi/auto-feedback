# auto-feedback

Automated homework feedback for Skillwill Python course. Opens each student's submission in the browser, captures it (screenshot or download), sends to Gemini for Georgian verbal feedback, and pastes it into the comment field — one student at a time.

## How it works

For each student on the Homeworks page:

1. **Click** "View Details" to open their submission
2. **Capture** — if PDF/image opens in a popup tab, screenshot it. If Word doc downloads, convert to PDF.
3. **Grade** — send to Gemini Flash, which reads the Colab screenshots and writes verbal feedback in Georgian
4. **Review** — you see the feedback in your terminal. Approve, edit, or skip.
5. **Paste** — the tool clicks "Send Feedback", fills the textbox, and submits
6. **Next student**

No file naming issues, no batch confusion — one student at a time, start to finish.

## Setup

### 1. Install

```bash
cd auto-feedback
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
playwright install chromium
sudo playwright install-deps chromium
```

LibreOffice is needed only if students submit `.docx`:

```bash
sudo apt install libreoffice-core
```

### 2. Get a Gemini API key

1. Go to [Google AI Studio](https://aistudio.google.com/apikey)
2. Click "Create API Key"

```bash
export GEMINI_API_KEY="your-key-here"
```

Cost: ~$0.001-0.005 per student. For 35 students ≈ $0.05-0.15 per assignment.

### 3. Save browser session

```bash
autofb login
```

Opens a browser. Log into admin.skillwill.com, then press Enter. Session saved to `auth.json` (gitignored).

## Usage

### Full flow (one student at a time)

```bash
autofb run --homework path/to/homework.md
```

Defaults to module "Python მონაცემთა ანალიზი" and group "ჯგუფი 2 (26-2". Override with:

```bash
autofb run --homework path/to/homework.md --module "Other Module" --group "Other Group"
```

For each student you'll see the generated feedback and can:
- **Enter** — approve and paste
- **e** — edit in your text editor first
- **s** — skip this student
- **q** — quit

### Test grading on a single PDF (no browser)

```bash
autofb grade-file student.pdf --homework path/to/homework.md
```

## File structure

```
auto-feedback/
├── src/auto_feedback/
│   ├── cli.py        # Click CLI — run, login, grade-file
│   ├── config.py     # Paths and env vars
│   ├── grader.py     # Gemini API — screenshot and PDF grading
│   └── browser.py    # Playwright — per-student loop on Skillwill admin
├── prompts/
│   └── grade.txt     # Georgian verbal feedback prompt
├── auth.json         # Saved browser session (gitignored)
└── .env              # API key (gitignored)
```
