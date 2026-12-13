from __future__ import annotations

import base64
import json
import subprocess
import tempfile
from pathlib import Path

from google import genai
from google.genai import types

from auto_feedback.config import GEMINI_API_KEY, GEMINI_MODEL, PROMPTS_DIR


def _load_prompt_template() -> str:
    return (PROMPTS_DIR / "grade.txt").read_text(encoding="utf-8")


def _convert_docx_to_pdf(docx_path: Path) -> Path:
    with tempfile.TemporaryDirectory() as tmpdir:
        subprocess.run(
            ["libreoffice", "--headless", "--convert-to", "pdf", "--outdir", tmpdir, str(docx_path)],
            check=True,
            capture_output=True,
        )
        pdf_name = docx_path.stem + ".pdf"
        result = Path(tmpdir) / pdf_name
        final = docx_path.with_suffix(".pdf")
        result.rename(final)
        return final


def _ensure_pdf(file_path: Path) -> Path:
    suffix = file_path.suffix.lower()
    if suffix == ".pdf":
        return file_path
    if suffix in (".docx", ".doc"):
        return _convert_docx_to_pdf(file_path)
    raise ValueError(f"Unsupported file type: {suffix}")


def build_prompt(homework_description: str, rubric: str, expected_output: str) -> str:
    template = _load_prompt_template()
    return template.format(
        homework_description=homework_description,
        rubric=rubric,
        expected_output=expected_output,
    )


def grade_submission(
    pdf_path: Path,
    prompt: str,
    api_key: str | None = None,
    model: str | None = None,
) -> dict:
    """Send a PDF to Gemini and get structured feedback."""
    key = api_key or GEMINI_API_KEY
    if not key:
        raise RuntimeError("GEMINI_API_KEY not set. Export it or pass --api-key.")

    model_name = model or GEMINI_MODEL
    client = genai.Client(api_key=key)

    pdf_path = _ensure_pdf(pdf_path)
    pdf_bytes = pdf_path.read_bytes()
    pdf_b64 = base64.b64encode(pdf_bytes).decode("ascii")

    response = client.models.generate_content(
        model=model_name,
        contents=[
            types.Content(
                parts=[
                    types.Part(
                        inline_data=types.Blob(mime_type="application/pdf", data=pdf_b64)
                    ),
                    types.Part(text=prompt),
                ]
            )
        ],
        config=types.GenerateContentConfig(
            temperature=0.3,
            response_mime_type="application/json",
        ),
    )

    raw = response.text
    return json.loads(raw)


def grade_batch(
    submissions_dir: Path,
    prompt: str,
    api_key: str | None = None,
    model: str | None = None,
) -> dict[str, dict]:
    """Grade all PDF/DOCX files in a directory. Returns {filename: result}."""
    results = {}
    files = sorted(
        f for f in submissions_dir.iterdir()
        if f.suffix.lower() in (".pdf", ".docx", ".doc")
    )
    for file_path in files:
        try:
            result = grade_submission(file_path, prompt, api_key, model)
            results[file_path.name] = result
        except Exception as e:
            results[file_path.name] = {"error": str(e)}
    return results
