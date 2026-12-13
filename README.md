# auto-feedback

Automated homework feedback pipeline for Skillwill Python course. Downloads student submissions (PDF/Word with Colab screenshots), grades them using Gemini vision, and uploads feedback — all in Georgian.

## Pipeline

```
download → grade → review → upload
```

1. **Download** — Playwright logs into admin.skillwill.com, downloads all submissions for an assignment
2. **Grade** — Gemini 3.8 Flash reads the PDF screenshots, scores against the rubric, writes Georgian feedback
3. **Review** — Interactive terminal review: approve, edit, or skip each feedback
4. **Upload** — Playwright navigates back and pastes feedback into each student's comment field

## Setup

### 1. Install

```bash
cd auto-feedback
python -m venv .venv
source .venv/bin/activate
pip install -e .
playwright install chromium
```

### 2. Get a Gemini API key

1. Go to [Google AI Studio](https://aistudio.google.com/apikey)
2. Click "Create API Key"
3. Copy the key

```bash
cp .env.example .env
# Edit .env and paste your key
```

Or export directly:

```bash
export GEMINI_API_KEY="your-key-here"
```

**Pricing**: Gemini 3.8 Flash costs ~$0.001-0.005 per submission. For 35 students that's ~$0.05-0.15 per assignment. The free tier allows 20 requests/day which may be tight — paid Tier 1 gives 1,000 RPM.

### 3. Save browser session

```bash
autofb login
```

This opens a browser. Log into admin.skillwill.com manually, then press Enter in the terminal. Your session is saved to `auth.json` (gitignored).

### 4. Customize selectors

The browser automation has placeholder CSS selectors. You need to record the actual ones from your platform:

```bash
playwright codegen --load-storage auth.json admin.skillwill.com
```

This opens a browser with your saved session. Click through the submission download flow — Playwright generates the Python code. Copy the selectors into `src/auto_feedback/browser.py` replacing the `[data-*]` placeholders.

## Usage

### Full pipeline

```bash
autofb run "https://admin.skillwill.com/assignments/123" \
    --homework ../tatia-skillwill-pda/practicals/module-01/homework/week-01-profile-card.md
```

### Individual steps

```bash
# Download submissions
autofb download "https://admin.skillwill.com/assignments/123"

# Grade (can point to any directory with PDFs)
autofb grade --homework path/to/homework.md --dir data/submissions/

# Review interactively
autofb review

# Upload feedback
autofb upload
autofb upload --dry-run  # preview without submitting
```

### Grade only (no browser needed)

If you download submissions manually, you can still use the grading:

```bash
# Put PDFs in data/submissions/, then:
autofb grade --homework path/to/homework.md
autofb review
```

## File structure

```
auto-feedback/
├── src/auto_feedback/
│   ├── cli.py        # Click CLI with subcommands
│   ├── config.py     # Paths and env vars
│   ├── grader.py     # Gemini API integration
│   └── browser.py    # Playwright download/upload
├── prompts/
│   └── grade.txt     # Georgian grading prompt template
├── data/
│   ├── submissions/  # Downloaded PDFs (gitignored)
│   └── feedback/     # Generated JSON feedback (gitignored)
├── auth.json         # Browser session (gitignored)
└── .env              # API key (gitignored)
```

## How grading works

1. The homework `.md` file is parsed to extract: description, rubric table, expected output
2. These are injected into `prompts/grade.txt` — a Georgian prompt that instructs Gemini to:
   - Read code from Colab screenshots in the PDF
   - Score each rubric criterion
   - Write specific, encouraging feedback in Georgian
3. The PDF is sent directly to Gemini's vision API (no OCR needed)
4. Gemini returns structured JSON: `{scores: {...}, feedback: "Georgian text"}`
5. The feedback text is ready to paste into the platform's comment field
