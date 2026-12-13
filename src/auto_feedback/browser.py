from __future__ import annotations

import time
from pathlib import Path

from playwright.sync_api import sync_playwright, Page, BrowserContext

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
    # Always navigate from College → Modules to ensure correct group
    college_btn = page.get_by_role("button", name="College")
    if college_btn.is_visible(timeout=3000):
        college_btn.click()
        time.sleep(0.5)

    modules_link = page.get_by_role("link", name="Modules")
    if modules_link.is_visible(timeout=3000):
        modules_link.click()
        page.wait_for_load_state("networkidle")

    page.get_by_role("link", name=module_name).click()
    page.wait_for_load_state("networkidle")
    page.get_by_role("link", name=group_name).click()
    page.wait_for_load_state("networkidle")
    page.get_by_role("tab", name="Homeworks").click()
    page.wait_for_load_state("networkidle")
    time.sleep(2)


def _set_page_size_100(page: Page) -> None:
    url = page.url
    if "paginate=100" in url:
        return
    if "paginate=" in url:
        import re
        url = re.sub(r"paginate=\d+", "paginate=100", url)
    elif "?" in url:
        url += "&paginate=100"
    else:
        url += "?paginate=100"
    page.goto(url, wait_until="networkidle")
    time.sleep(2)


def _extract_images_from_docx(docx_bytes: bytes) -> list[bytes]:
    """Extract all images from a DOCX file (Colab screenshots)."""
    import io
    from docx import Document

    doc = Document(io.BytesIO(docx_bytes))
    images = []
    for rel in doc.part.rels.values():
        if "image" in rel.reltype:
            images.append(rel.target_part.blob)
    return images


def _extract_text_from_docx(docx_bytes: bytes) -> str:
    """Extract all text from a DOCX file (fallback when no images)."""
    import io
    from docx import Document

    doc = Document(io.BytesIO(docx_bytes))
    return "\n".join(p.text for p in doc.paragraphs if p.text.strip())


def _get_table_rows(page: Page) -> list:
    return page.locator("table tbody tr").all()


def _get_assignment_name(row) -> str:
    try:
        cells = row.locator("td").all()
        if cells:
            return cells[0].inner_text(timeout=2000).strip()
    except Exception:
        pass
    return ""


def _get_student_name(row) -> str:
    try:
        cells = row.locator("td").all()
        if len(cells) >= 2:
            return cells[1].inner_text(timeout=2000).strip()
    except Exception:
        pass
    return "Unknown"


def _has_feedback(row) -> bool:
    try:
        cells = row.locator("td").all()
        if len(cells) >= 5:
            feedback_date = cells[4].inner_text(timeout=2000).strip()
            return feedback_date != "-" and feedback_date != ""
    except Exception:
        pass
    return False


def _close_dialog(page: Page) -> None:
    try:
        close_btn = page.get_by_role("button", name="Close")
        if close_btn.is_visible(timeout=1000):
            close_btn.click()
            time.sleep(0.5)
            return
    except Exception:
        pass
    page.keyboard.press("Escape")
    time.sleep(0.5)


def _fetch_submission(context: BrowserContext, href: str) -> tuple[str, bytes]:
    """
    Fetch submission from S3 URL. Handles three cases:
    - DOCX/DOC: triggers a download → returns (".docx", file_bytes)
    - PDF: fetch raw bytes → returns (".pdf", pdf_bytes)
    - Image: opens in browser → returns ("screenshot", png_bytes)
    """
    new_page = context.new_page()

    # Try expect_download first (short timeout for DOCX files)
    try:
        with new_page.expect_download(timeout=8000) as dl_info:
            try:
                new_page.goto(href, timeout=15000)
            except Exception:
                pass
        download = dl_info.value
        dl_path = download.path()
        file_bytes = Path(dl_path).read_bytes()
        ext = Path(download.suggested_filename).suffix.lower()
        new_page.close()
        return ext, file_bytes
    except Exception:
        pass

    new_page.close()

    # No download — fetch raw bytes directly (captures full PDF, all pages)
    try:
        response = context.request.get(href)
        content_type = response.headers.get("content-type", "")
        raw_bytes = response.body()
        if "pdf" in content_type:
            return ".pdf", raw_bytes
        if "image" in content_type:
            return "screenshot", raw_bytes
    except Exception:
        pass

    # Last resort — reopen and screenshot
    new_page = context.new_page()
    try:
        new_page.goto(href, timeout=15000)
        new_page.wait_for_load_state("networkidle")
    except Exception:
        pass
    time.sleep(2)
    screenshot = new_page.screenshot(full_page=True)
    new_page.close()
    return "screenshot", screenshot


def process_students(
    module_name: str,
    group_name: str,
    prompt: str,
    homework_name: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
    on_feedback: callable = None,
) -> list[dict]:
    """
    One-by-one loop through students on the Homeworks page.

    For each row:
    1. Read student name from table
    2. Click View Details → get the S3 download link
    3. Download the file (docx/pdf) → convert if needed → send to Gemini
    4. Show feedback for review
    5. Click Send Feedback → paste and submit
    """
    from auto_feedback.grader import grade_pdf, grade_screenshot, grade_text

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
        _set_page_size_100(page)
        homeworks_url = page.url

        rows = _get_table_rows(page)
        total = len(rows)
        print(f"Found {total} student submissions.")

        for i in range(total):
            rows = _get_table_rows(page)
            if i >= len(rows):
                break
            row = rows[i]

            if homework_name:
                assignment = _get_assignment_name(row)
                if homework_name.lower() not in assignment.lower():
                    continue

            student_name = _get_student_name(row)
            print(f"\n[{i+1}/{total}] {student_name}...", end="")

            if _has_feedback(row):
                print(" already has feedback, skipping.")
                results.append({"student_name": student_name, "status": "already_done", "feedback": ""})
                continue

            print()

            # Click View Details
            view_btn = row.get_by_role("button", name="View Details")
            if not view_btn.is_visible(timeout=2000):
                results.append({"student_name": student_name, "status": "no_submission", "feedback": ""})
                continue

            # Click might open a popup (PDF) or a dialog (DOCX/other)
            content_type = None
            content_bytes = None
            try:
                with page.expect_popup(timeout=5000) as popup_info:
                    view_btn.click()
                popup_page = popup_info.value
                try:
                    popup_page.wait_for_load_state("networkidle", timeout=10000)
                except Exception:
                    pass
                popup_url = popup_page.url
                popup_page.close()
                content_type, content_bytes = _fetch_submission(context, popup_url)
                print(f"  Fetched: {content_type} ({len(content_bytes)} bytes)")
            except Exception:
                # No popup — check dialog for a link
                page.wait_for_load_state("networkidle")
                time.sleep(1)

                dialog = page.get_by_role("dialog").first
                link = dialog.get_by_role("link").first
                if not link.is_visible(timeout=3000):
                    _close_dialog(page)
                    results.append({"student_name": student_name, "status": "no_submission", "feedback": ""})
                    continue

                href = link.get_attribute("href")
                if not href:
                    _close_dialog(page)
                    results.append({"student_name": student_name, "status": "error", "feedback": "No href on link"})
                    continue

                _close_dialog(page)

                try:
                    content_type, content_bytes = _fetch_submission(context, href)
                    print(f"  Fetched: {content_type} ({len(content_bytes)} bytes)")
                except Exception as e:
                    print(f"  Fetch error: {e}")
                    results.append({"student_name": student_name, "status": "error", "feedback": f"Fetch error: {e}"})
                    continue

            # Send to Gemini
            try:
                if content_type == "screenshot":
                    feedback = grade_screenshot(content_bytes, prompt, api_key=api_key, model=model)
                elif content_type in (".docx", ".doc"):
                    images = _extract_images_from_docx(content_bytes)
                    if images:
                        feedback = grade_screenshot(images, prompt, api_key=api_key, model=model)
                    else:
                        text = _extract_text_from_docx(content_bytes)
                        if not text:
                            print("  No images or text found in DOCX")
                            results.append({"student_name": student_name, "status": "error", "feedback": "Empty DOCX"})
                            continue
                        print("  No images, using text fallback")
                        feedback = grade_text(text, prompt, api_key=api_key, model=model)
                else:
                    feedback = grade_pdf(content_bytes, prompt, api_key=api_key, model=model)
            except Exception as e:
                print(f"  Grading error: {e}")
                if "RESOURCE_EXHAUSTED" in str(e) or "429" in str(e):
                    print("\n  API quota exhausted. Stopping.")
                    results.append({"student_name": student_name, "status": "error", "feedback": f"Grading error: {e}"})
                    break
                results.append({"student_name": student_name, "status": "error", "feedback": f"Grading error: {e}"})
                continue

            # Let the caller review/edit
            final_feedback = feedback
            if on_feedback:
                final_feedback = on_feedback(student_name, feedback, page)

            if final_feedback is None:
                results.append({"student_name": student_name, "status": "skipped", "feedback": feedback})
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

                dialog = page.get_by_role("dialog", name="Send Feedback")
                submit_btn = dialog.get_by_role("button").filter(has_text="Send")
                submit_btn.click()
                page.wait_for_load_state("networkidle")
                time.sleep(1)
                page.goto(homeworks_url, wait_until="networkidle")
                time.sleep(1)

            results.append({"student_name": student_name, "status": "submitted", "feedback": final_feedback})

        context.storage_state(path=str(AUTH_FILE))
        browser.close()

    return results
