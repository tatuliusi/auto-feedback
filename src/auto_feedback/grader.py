from __future__ import annotations

import base64
from pathlib import Path

from google import genai
from google.genai import types

from auto_feedback.config import GEMINI_API_KEY, GEMINI_MODEL, PROMPTS_DIR


def _load_prompt_template() -> str:
    return (PROMPTS_DIR / "grade.txt").read_text(encoding="utf-8")


def build_prompt(homework_description: str, rubric: str, expected_output: str) -> str:
    template = _load_prompt_template()
    return template.format(
        homework_description=homework_description,
        rubric=rubric,
        expected_output=expected_output,
    )


def grade_screenshot(
    screenshot_bytes: bytes | list[bytes],
    prompt: str,
    api_key: str | None = None,
    model: str | None = None,
) -> str:
    """Send one or more images to Gemini and get verbal feedback in Georgian."""
    key = api_key or GEMINI_API_KEY
    if not key:
        raise RuntimeError("GEMINI_API_KEY not set. Export it or pass --api-key.")

    model_name = model or GEMINI_MODEL
    client = genai.Client(api_key=key)

    if isinstance(screenshot_bytes, bytes):
        screenshot_bytes = [screenshot_bytes]

    parts = []
    for img in screenshot_bytes:
        img_b64 = base64.b64encode(img).decode("ascii")
        parts.append(types.Part(inline_data=types.Blob(mime_type="image/png", data=img_b64)))
    parts.append(types.Part(text=prompt))

    response = client.models.generate_content(
        model=model_name,
        contents=[types.Content(parts=parts)],
        config=types.GenerateContentConfig(temperature=0.3),
    )

    return response.text.strip()


def grade_pdf(
    pdf_bytes: bytes,
    prompt: str,
    api_key: str | None = None,
    model: str | None = None,
) -> str:
    """Send a PDF to Gemini and get verbal feedback in Georgian."""
    key = api_key or GEMINI_API_KEY
    if not key:
        raise RuntimeError("GEMINI_API_KEY not set. Export it or pass --api-key.")

    model_name = model or GEMINI_MODEL
    client = genai.Client(api_key=key)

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
        config=types.GenerateContentConfig(temperature=0.3),
    )

    return response.text.strip()


def grade_text(
    code_text: str,
    prompt: str,
    api_key: str | None = None,
    model: str | None = None,
) -> str:
    """Send plain text code to Gemini and get verbal feedback in Georgian."""
    key = api_key or GEMINI_API_KEY
    if not key:
        raise RuntimeError("GEMINI_API_KEY not set. Export it or pass --api-key.")

    model_name = model or GEMINI_MODEL
    client = genai.Client(api_key=key)

    response = client.models.generate_content(
        model=model_name,
        contents=[
            types.Content(
                parts=[
                    types.Part(text=f"სტუდენტის კოდი:\n\n{code_text}\n\n---\n\n{prompt}"),
                ]
            )
        ],
        config=types.GenerateContentConfig(temperature=0.3),
    )

    return response.text.strip()
