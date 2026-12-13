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
    time.sleep(2)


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


def _get_table_rows(page: Page) -> list:
    """Get all data rows from the homeworks table (skip header)."""
    return page.locator("table tbody tr").all()


def _get_student_name(row) -> str:
    """Extract student name from the User Name column (2nd column)."""
    try:
        cells = row.locator("td").all()
        if len(cells) >= 2:
            return cells[1].inner_text(timeout=2000).strip()
    except Exception:
        pass
    return "Unknown"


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

    For each row in the table:
    1. Read student name from the User Name column
    2. Click "View Details" to open their submission dialog
    3. Click the submission link (opens popup or triggers download)
    4. Screenshot the popup or handle the download
    5. Send to Gemini → get verbal Georgian feedback
    6. Call on_feedback for review/edit
    7. Click "Send Feedback", fill the textbox, submit
    8. Next student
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

        rows = _get_table_rows(page)
        total = len(rows)
        print(f"Found {total} student submissions.")

        for i in range(total):
            # Re-query rows each iteration (DOM may refresh)
            rows = _get_table_rows(page)
            if i >= len(rows):
                break
            row = rows[i]

            student_name = _get_student_name(row)

            # Click View Details in this row
            view_btn = row.get_by_role("button", name="View Details")
            if not view_btn.is_visible(timeout=2000):
                results.append({
                    "student_name": student_name,
                    "status": "no_submission",
                    "feedback": "",
                })
                continue

            view_btn.click()
            page.wait_for_load_state("networkidle")
            time.sleep(1)

            # Find the submission link in the dialog
            submission_link = page.get_by_role("link").filter(has_text="კვირა").first
            if not submission_link.is_visible(timeout=3000):
                page.keyboard.press("Escape")
                time.sleep(0.5)
                results.append({
                    "student_name": student_name,
                    "status": "no_submission",
                    "feedback": "",
                })
                continue

            # Listen for download (Word docs) and popup (PDFs/images)
            download_triggered = None

            def on_download(dl):
                nonlocal download_triggered
                download_triggered = dl

            page.on("download", on_download)

            popup_page = None
            try:
                with page.expect_popup(timeout=10000) as popup_info:
                    submission_link.click()
                popup_page = popup_info.value
            except Exception:
                pass

            time.sleep(2)
            page.remove_listener("download", on_download)

            # Capture content — screenshot popup or handle download
            try:
                if popup_page and not popup_page.is_closed():
                    screenshot = _capture_popup_as_screenshot(popup_page)
                    feedback = grade_screenshot(screenshot, prompt, api_key=api_key, model=model)
                elif download_triggered:
                    dl_path = download_triggered.path()
                    file_bytes = Path(dl_path).read_bytes()
                    suggested = download_triggered.suggested_filename.lower()
                    if suggested.endswith((".docx", ".doc")):
                        pdf_bytes = _convert_docx_to_pdf_bytes(file_bytes)
                        feedback = grade_pdf(pdf_bytes, prompt, api_key=api_key, model=model)
                    else:
                        feedback = grade_pdf(file_bytes, prompt, api_key=api_key, model=model)
                else:
                    page.keyboard.press("Escape")
                    time.sleep(0.5)
                    results.append({
                        "student_name": student_name,
                        "status": "error",
                        "feedback": "Could not open submission",
                    })
                    continue
            except Exception as e:
                page.keyboard.press("Escape")
                time.sleep(0.5)
                results.append({
                    "student_name": student_name,
                    "status": "error",
                    "feedback": f"Gemini error: {e}",
                })
                continue

            # Close the detail dialog
            page.keyboard.press("Escape")
            time.sleep(0.5)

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

            # Click Send Feedback for this row
            rows = _get_table_rows(page)
            if i < len(rows):
                send_btn = rows[i].get_by_role("button", name="Send Feedback")
                send_btn.click()
                page.wait_for_load_state("networkidle")
                time.sleep(0.5)

                feedback_input = page.get_by_role("textbox", name="Feedback")
                feedback_input.fill(final_feedback)

                # Find and click the submit button in the dialog
                dialog = page.get_by_role("dialog", name="Send Feedback")
                submit_btn = dialog.get_by_role("button").filter(has_text="Send")
                submit_btn.click()
                page.wait_for_load_state("networkidle")
                time.sleep(1)

            results.append({
                "student_name": student_name,
                "status": "submitted",
                "feedback": final_feedback,
            })

        context.storage_state(path=str(AUTH_FILE))
        browser.close()

    return results
