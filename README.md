# Auto Feedback

Automated homework feedback tool for Skillwill courses.

Opens each student's submission in the browser, captures it (screenshot, PDF, or Word doc), sends it to Gemini for verbal feedback in Georgian, and pastes it into the comment field. One student at a time, fully reviewed before submitting.

## How it works

For each student on the Homeworks page:

1. **Check** if feedback was already sent. If yes, skip.
2. **Open** the submission via "View Details".
3. **Capture** the submission:
   - PDF: download the full document
   - Word (.docx) with screenshots: extract embedded images
   - Word (.docx) text only: extract the text content
   - Direct screenshot/image: capture as-is
4. **Grade** by sending the captured content to Gemini Flash.
5. **Review** the generated feedback in your terminal.
6. **Submit** or edit/skip based on your decision.
7. **Move to the next student.**

## Setup

### 1. Install dependencies

```bash
cd auto-feedback
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
playwright install chromium
sudo playwright install-deps chromium
```

### 2. Configure the Gemini API key

1. Go to [Google AI Studio](https://aistudio.google.com/apikey)
2. Click "Create API Key"
3. Create your `.env` file:

```bash
cp .env.example .env
```

4. Open `.env` and paste your key.

> **Pricing:** The free tier allows 20 requests/day.
> With billing enabled, it costs roughly $0.001-0.005 per student.
> For a class of 35 students, that's about $0.05-0.15 per assignment.

### 3. Save your browser session

```bash
autofb login
```

This opens a browser window. Log into the admin platform, then come back to the terminal and press Enter. Your session is saved to `auth.json` (gitignored).

## Usage

### Running the feedback loop

```bash
source .venv/bin/activate
autofb run
```

To process only a specific homework:

```bash
autofb run --homework "კვირა 2 დავალება 3"
```

Default module and group:
- Module: `Python მონაცემთა ანალიზი`
- Group: `ჯგუფი 2 (26-2`

To override:

```bash
autofb run --module "Other Module" --group "Other Group"
```

### Interactive review

For each student, you will see the generated feedback and choose an action:

| Key | Action |
|-----|--------|
| `Enter` | Approve and submit |
| `e` | Edit in your text editor, then submit |
| `s` | Skip this student |
| `q` | Quit |

Students who already received feedback are automatically skipped.

### Test grading without the browser

To grade a single PDF file locally:

```bash
autofb grade-file student.pdf
```

## Supported submission formats

| Format | Handling |
|--------|----------|
| PDF | Full document downloaded and sent to Gemini |
| Word (.docx) with screenshots | Embedded images extracted and sent to Gemini |
| Word (.docx) text only | Text content extracted and sent to Gemini |
| Screenshot / image | Captured directly and sent to Gemini |

## Contributing

Contributions are welcome. If you have ideas, suggestions, or bug reports:

1. Open an [issue](https://github.com/tatuliusi/auto-feedback/issues) to describe the problem or feature request.
2. Fork the repo and create a branch for your changes.
3. Submit a [pull request](https://github.com/tatuliusi/auto-feedback/pulls) with a clear description of what you changed and why.

## Project structure

```
auto-feedback/
├── src/auto_feedback/
│   ├── cli.py          # CLI commands: run, login, grade-file
│   ├── config.py       # Paths and environment variables
│   ├── grader.py       # Gemini API: screenshot, PDF, and text grading
│   └── browser.py      # Playwright: navigation and per-student loop
├── prompts/
│   └── grade.txt       # Feedback prompt template (Georgian)
├── .env.example        # Template for API key configuration
├── .env                # Your API key (gitignored)
└── auth.json           # Saved browser session (gitignored)
```
