import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(PROJECT_ROOT / ".env")
PROMPTS_DIR = PROJECT_ROOT / "prompts"
AUTH_FILE = PROJECT_ROOT / "auth.json"

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
SKILLWILL_URL = os.environ.get("SKILLWILL_URL", "https://admin.skillwill.com")
