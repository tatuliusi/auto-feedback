from __future__ import annotations

import time
from pathlib import Path

from playwright.sync_api import sync_playwright, Page, BrowserContext, Download

from auto_feedback.config import AUTH_FILE, SKILLWILL_URL


def save_auth() -> None:
    """Open a browser for manual login, then save session to auth.json."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()
        page.goto(SKILLWILL_URL)
        input("Log in manually, then press Enter here to save session...")
        context.storage_state(path=str(AUTH_FILE))
        browser.close()


def _capture_visible_content(page: Page) -> tuple[str, bytes]:
    """
    Capture whatever is currently displayed in the browser.

    Returns (content_type, data) where:
    - ("screenshot", png_bytes) for images/PDFs rendered in browser
    - content is always a full-page screenshot since PDFs and images
      open directly in the browser viewer
    """
    page.wait_for_load_state("networkidle")
    time.sleep(1)
    screenshot = page.screenshot(full_page=True)
    return "screenshot", screenshot


def _handle_download(download: Download) -> tuple[str, bytes]:
    """
    Handle a file download (Word docs that can't open in browser).
    Saves to a temp path, reads bytes, returns (content_type, data).
    """
    path = Path(download.path())
    file_bytes = path.read_bytes()
    suggested = download.suggested_filename.lower()

    if suggested.endswith(".pdf"):
        return "pdf", file_bytes
    elif suggested.endswith((".docx", ".doc")):
        return "docx", file_bytes
    else:
        return "unknown", file_bytes


def process_students(
    assignment_url: str,
    prompt: str,
    api_key: str | None = None,
    model: str | None = None,
    on_feedback: callable = None,
) -> list[dict]:
    """
    One-by-one loop: for each student, open submission, capture it
    (screenshot if it opens in browser, download if Word), send to Gemini,
    then yield the feedback for review/paste.

    Handles three cases:
    - PDF opens in browser → screenshot the viewer
    - Image opens in browser → screenshot it
    - Word doc triggers download → send file bytes to Gemini

    CUSTOMIZE the selectors marked with --- CUSTOMIZE --- for your platform.

    on_feedback(student_name, feedback_text, page) is called after Gemini
    returns. It should return the final text to paste (or None to skip).
    """
    from auto_feedback.grader import grade_screenshot, grade_pdf

    results = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context = browser.new_context(
            storage_state=str(AUTH_FILE) if AUTH_FILE.exists() else None,
            accept_downloads=True,
        )
        page = context.new_page()
        page.goto(assignment_url, wait_until="networkidle")

        # --- CUSTOMIZE: selector for all student rows on the assignment page ---
        student_rows = page.locator("[data-student-submission]").all()
        total = len(student_rows)

        for i in range(total):
            # Re-query rows each iteration (DOM may change after navigation)
            page.goto(assignment_url, wait_until="networkidle")
            rows = page.locator("[data-student-submission]").all()
            if i >= len(rows):
                break
            row = rows[i]

            # --- CUSTOMIZE: selector for student name within the row ---
            student_name = row.locator("[data-student-name]").inner_text().strip()

            # Try to detect if clicking will trigger a download (Word docs)
            # or open in browser (PDFs/images).
            # We set up a download listener and a navigation race.
            download_triggered = None

            def on_download(dl):
                nonlocal download_triggered
                download_triggered = dl

            page.on("download", on_download)

            # --- CUSTOMIZE: click to open the student's submission ---
            row.click()

            # Give the browser a moment to either navigate or start a download
            time.sleep(2)

            if download_triggered:
                # Word doc or other downloadable file
                content_type, file_bytes = _handle_download(download_triggered)
                page.remove_listener("download", on_download)

                try:
                    if content_type == "pdf":
                        feedback = grade_pdf(file_bytes, prompt, api_key=api_key, model=model)
                    elif content_type in ("docx", "unknown"):
                        # For Word docs, convert to PDF first via libreoffice,
                        # then send to Gemini. Or use the raw bytes approach.
                        import subprocess, tempfile
                        with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as tmp:
                            tmp.write(file_bytes)
                            tmp_path = Path(tmp.name)
                        # Convert to PDF
                        subprocess.run(
                            ["libreoffice", "--headless", "--convert-to", "pdf",
                             "--outdir", str(tmp_path.parent), str(tmp_path)],
                            check=True, capture_output=True,
                        )
                        pdf_path = tmp_path.with_suffix(".pdf")
                        pdf_bytes = pdf_path.read_bytes()
                        tmp_path.unlink(missing_ok=True)
                        pdf_path.unlink(missing_ok=True)
                        feedback = grade_pdf(pdf_bytes, prompt, api_key=api_key, model=model)
                    else:
                        feedback = grade_pdf(file_bytes, prompt, api_key=api_key, model=model)
                except Exception as e:
                    results.append({
                        "student_name": student_name,
                        "status": "error",
                        "feedback": f"Gemini error: {e}",
                    })
                    continue
            else:
                # PDF or image opened in browser — screenshot it
                page.remove_listener("download", on_download)
                page.wait_for_load_state("networkidle")
                time.sleep(1)
                screenshot = page.screenshot(full_page=True)

                try:
                    feedback = grade_screenshot(
                        screenshot, prompt, api_key=api_key, model=model,
                    )
                except Exception as e:
                    results.append({
                        "student_name": student_name,
                        "status": "error",
                        "feedback": f"Gemini error: {e}",
                    })
                    continue

            # Let the caller review/edit the feedback
            final_feedback = feedback
            if on_feedback:
                final_feedback = on_feedback(student_name, feedback, page)

            if final_feedback is None:
                results.append({
                    "student_name": student_name,
                    "status": "skipped",
                    "feedback": feedback,
                })
                continue

            # --- CUSTOMIZE: navigate back and find the comment field ---
            # You may need to go back to the assignment page or click a
            # feedback tab. Update these selectors for your platform.
            page.goto(assignment_url, wait_until="networkidle")
            rows = page.locator("[data-student-submission]").all()
            if i < len(rows):
                # --- CUSTOMIZE: open feedback form for this student ---
                feedback_btn = rows[i].locator("[data-feedback-btn]")
                feedback_btn.click()
                page.wait_for_load_state("networkidle")

                comment_field = page.locator("textarea.comment, [data-comment-field], #feedback-text")
                comment_field.fill(final_feedback)

                submit_btn = page.locator("button[type='submit'], [data-submit-feedback]")
                submit_btn.click()
                page.wait_for_load_state("networkidle")

            results.append({
                "student_name": student_name,
                "status": "submitted",
                "feedback": final_feedback,
            })

            time.sleep(1)

        browser.close()

    return results
