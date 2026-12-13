from __future__ import annotations

import subprocess
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright, Page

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


def _navigate_to_homeworks(page: Page, module_name: str, group_name: str) -> None:
    """Navigate from the dashboard to a specific group's Homeworks tab."""
    page.get_by_role("button", name="College").click()
    page.get_by_role("link", name="Modules").click()
    page.get_by_role("link", name=module_name).click()
    page.get_by_role("link", name=group_name).click()
    page.get_by_role("tab", name="Homeworks").click()
    page.wait_for_load_state("networkidle")


def _set_page_size(page: Page, size: str = "100") -> None:
    """Set pagination to show all students (100 per page)."""
    page.get_by_role("option", name=size).click()
    page.wait_for_load_state("networkidle")


def _capture_popup_as_screenshot(popup: Page) -> bytes:
    """Screenshot a popup page (PDF/image opened in new tab)."""
    popup.wait_for_load_state("networkidle")
    time.sleep(2)
    screenshot = popup.screenshot(full_page=True)
    popup.close()
    return screenshot


def _convert_docx_to_pdf_bytes(docx_bytes: bytes) -> bytes:
    """Convert Word doc bytes to PDF bytes via LibreOffice."""
    with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as tmp:
        tmp.write(docx_bytes)
        tmp_path = Path(tmp.name)
    subprocess.run(
        ["libreoffice", "--headless", "--convert-to", "pdf",
         "--outdir", str(tmp_path.parent), str(tmp_path)],
        check=True, capture_output=True,
    )
    pdf_path = tmp_path.with_suffix(".pdf")
    pdf_bytes = pdf_path.read_bytes()
    tmp_path.unlink(missing_ok=True)
    pdf_path.unlink(missing_ok=True)
    return pdf_bytes


def process_students(
    module_name: str,
    group_name: str,
    prompt: str,
    api_key: str | None = None,
    model: str | None = None,
    on_feedback: callable = None,
) -> list[dict]:
    """
    One-by-one loop through students on the Homeworks page.

    For each student:
    1. Click "View Details"
    2. Click the submission link (opens popup + may trigger download)
    3. Screenshot the popup OR handle the download
    4. Send to Gemini → get verbal Georgian feedback
    5. Call on_feedback for review/edit
    6. Click "Send Feedback", fill the textbox, submit
    7. Next student

    on_feedback(student_name, feedback_text, page) should return
    the final text to paste, or None to skip.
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
        page.goto(SKILLWILL_URL, wait_until="networkidle")

        _navigate_to_homeworks(page, module_name, group_name)
        _set_page_size(page)

        # Find all "View Details" buttons — one per student
        detail_buttons = page.get_by_role("button", name="View Details").all()
        total = len(detail_buttons)

        for i in range(total):
            # Re-query buttons each iteration (DOM refreshes after dialog close)
            detail_buttons = page.get_by_role("button", name="View Details").all()
            if i >= len(detail_buttons):
                break

            detail_buttons[i].click()
            page.wait_for_load_state("networkidle")
            time.sleep(1)

            # Try to get the student name from the detail view
            # (adjust if needed — depends on what the detail panel shows)
            student_name = f"Student {i + 1}"
            try:
                # The dialog/detail view likely shows the student name somewhere
                dialog = page.locator(".new-ui-dialog, [role='dialog']").first
                if dialog.is_visible():
                    header_text = dialog.locator("h2, h3, .student-name, .title").first.inner_text(timeout=2000)
                    if header_text:
                        student_name = header_text.strip()
            except Exception:
                pass

            # Find and click the submission link (opens popup + may download)
            submission_link = page.get_by_role("link").filter(has_text="კვირა").first
            if not submission_link.is_visible(timeout=2000):
                # No submission for this student
                page.locator(".new-ui-dialog-overlay").click()
                results.append({
                    "student_name": student_name,
                    "status": "no_submission",
                    "feedback": "",
                })
                continue

            # Set up listeners for both popup and download
            download_triggered = None
            popup_page = None

            def on_download(dl):
                nonlocal download_triggered
                download_triggered = dl

            page.on("download", on_download)

            with page.expect_popup(timeout=10000) as popup_info:
                submission_link.click()

            try:
                popup_page = popup_info.value
            except Exception:
                popup_page = None

            time.sleep(2)
            page.remove_listener("download", on_download)

            # Decide how to capture the content
            try:
                if popup_page and not popup_page.is_closed():
                    # PDF or image opened in a new tab — screenshot it
                    screenshot = _capture_popup_as_screenshot(popup_page)
                    feedback = grade_screenshot(screenshot, prompt, api_key=api_key, model=model)
                elif download_triggered:
                    # Word doc or other file downloaded
                    dl_path = download_triggered.path()
                    file_bytes = Path(dl_path).read_bytes()
                    suggested = download_triggered.suggested_filename.lower()
                    if suggested.endswith((".docx", ".doc")):
                        pdf_bytes = _convert_docx_to_pdf_bytes(file_bytes)
                        feedback = grade_pdf(pdf_bytes, prompt, api_key=api_key, model=model)
                    else:
                        feedback = grade_pdf(file_bytes, prompt, api_key=api_key, model=model)
                else:
                    results.append({
                        "student_name": student_name,
                        "status": "error",
                        "feedback": "Could not open submission",
                    })
                    page.locator(".new-ui-dialog-overlay").click()
                    continue
            except Exception as e:
                results.append({
                    "student_name": student_name,
                    "status": "error",
                    "feedback": f"Gemini error: {e}",
                })
                page.locator(".new-ui-dialog-overlay").click()
                continue

            # Let the caller review/edit
            final_feedback = feedback
            if on_feedback:
                final_feedback = on_feedback(student_name, feedback, page)

            if final_feedback is None:
                page.locator(".new-ui-dialog-overlay").click()
                results.append({
                    "student_name": student_name,
                    "status": "skipped",
                    "feedback": feedback,
                })
                continue

            # Close the detail dialog, then click Send Feedback
            page.locator(".new-ui-dialog-overlay").click()
            time.sleep(0.5)

            # Re-query and click Send Feedback for this student
            send_buttons = page.get_by_role("button", name="Send Feedback").all()
            if i < len(send_buttons):
                send_buttons[i].click()
                page.wait_for_load_state("networkidle")
                time.sleep(0.5)

                # Fill the feedback textbox in the dialog
                feedback_input = page.get_by_role("textbox", name="Feedback")
                feedback_input.fill(final_feedback)

                # Submit the feedback dialog
                dialog = page.get_by_role("dialog", name="Send Feedback")
                submit_btn = dialog.get_by_role("button", name="Send").or_(
                    dialog.get_by_role("button", name="Submit")
                )
                submit_btn.click()
                page.wait_for_load_state("networkidle")

            results.append({
                "student_name": student_name,
                "status": "submitted",
                "feedback": final_feedback,
            })

            time.sleep(1)

        context.storage_state(path=str(AUTH_FILE))
        browser.close()

    return results
