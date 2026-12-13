# auto-feedback

Automated homework feedback for Skillwill courses. Opens each student's submission in the browser, captures it (screenshot, PDF, or Word doc), sends to Gemini for verbal feedback in Georgian, and pastes it into the comment field — one student at a time.

## How it works

For each student on the Homeworks page:

1. **Check** — skip if feedback was already sent
2. **Open** — click "View Details" to get the submission
3. **Capture** — PDF: download raw bytes. Word doc: extract images (or text if no images). Screenshot: capture directly.
4. **Grade** — send to Gemini Flash, which reads the student's code and writes verbal feedback in Georgian
5. **Review** — you see the feedback in your terminal. Approve, edit, or skip.
6. **Paste** — clicks "Send Feedback", fills the textbox, and submits
7. **Next student**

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

### 2. Get a Gemini API key

1. Go to [Google AI Studio](https://aistudio.google.com/apikey)
2. Click "Create API Key"
3. Copy `.env.example` to `.env` and paste your key:

```bash
cp .env.example .env
# edit .env and add your key
```

The free tier allows 20 requests/day. With billing enabled: ~$0.001-0.005 per student, ~$0.05-0.15 per assignment for 35 students.

### 3. Save browser session

```bash
autofb login
```

Opens a browser. Log into the admin platform, then press Enter. Session saved to `auth.json` (gitignored).

## Usage

### Full flow

```bash
source .venv/bin/activate
export $(grep -v '^#' .env | xargs)
autofb run
```

Defaults to module "Python მონაცემთა ანალიზი" and group "ჯგუფი 2 (26-2". Override with:

```bash
autofb run --module "Other Module" --group "Other Group"
```

For each student you'll see the generated feedback and can:
- **Enter** — approve and paste
- **e** — edit in your text editor first
- **s** — skip this student
- **q** — quit

Students who already have feedback are automatically skipped.

### Test grading on a single PDF (no browser)

```bash
autofb grade-file student.pdf
```

## Submission formats supported

| Format | How it's handled |
|--------|-----------------|
| PDF | Downloaded as raw bytes, sent directly to Gemini |
| Word (.docx) with screenshots | Images extracted via python-docx, sent to Gemini |
| Word (.docx) text only | Text extracted, sent to Gemini as code |
| Screenshot/image | Captured directly, sent to Gemini |

## File structure

```
auto-feedback/
├── src/auto_feedback/
│   ├── cli.py        # Click CLI — run, login, grade-file
│   ├── config.py     # Paths and env vars
│   ├── grader.py     # Gemini API — screenshot, PDF, and text grading
│   └── browser.py    # Playwright — per-student loop on the admin platform
├── prompts/
│   └── grade.txt     # Georgian verbal feedback prompt
├── .env.example      # Template for API key config
├── auth.json         # Saved browser session (gitignored)
└── .env              # Your API key (gitignored)
```
