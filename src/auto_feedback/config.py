import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = PROJECT_ROOT / "data"
SUBMISSIONS_DIR = DATA_DIR / "submissions"
FEEDBACK_DIR = DATA_DIR / "feedback"
PROMPTS_DIR = PROJECT_ROOT / "prompts"
AUTH_FILE = PROJECT_ROOT / "auth.json"

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
SKILLWILL_URL = os.environ.get("SKILLWILL_URL", "https://admin.skillwill.com")
