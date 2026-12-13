from __future__ import annotations

import json
import time
from pathlib import Path

from playwright.sync_api import sync_playwright, BrowserContext

from auto_feedback.config import AUTH_FILE, SKILLWILL_URL, SUBMISSIONS_DIR, FEEDBACK_DIR


MANIFEST_FILE = SUBMISSIONS_DIR / "manifest.json"


def _get_context(playwright, headless: bool = False) -> BrowserContext:
    browser = playwright.chromium.launch(headless=headless)
    if AUTH_FILE.exists():
        return browser.new_context(storage_state=str(AUTH_FILE))
    return browser.new_context()


def save_auth(headless: bool = False) -> None:
    """Open a browser for manual login, then save session to auth.json."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()
        page.goto(SKILLWILL_URL)
        input("Log in manually, then press Enter here to save session...")
        context.storage_state(path=str(AUTH_FILE))
        browser.close()


def download_submissions(
    assignment_url: str,
    headless: bool = False,
    download_dir: Path | None = None,
) -> list[dict]:
    """
    Download all student submissions from an assignment page.

    This function needs to be customized for your platform's DOM structure.
    Use `playwright codegen admin.skillwill.com` to record the navigation
    and update the selectors below.

    Returns a manifest: list of {student_name, file_path, submission_url}.
    """
    dest = download_dir or SUBMISSIONS_DIR
    dest.mkdir(parents=True, exist_ok=True)
    manifest = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        context = browser.new_context(
            storage_state=str(AUTH_FILE) if AUTH_FILE.exists() else None,
            accept_downloads=True,
        )
        page = context.new_page()
        page.goto(assignment_url, wait_until="networkidle")

        # --- CUSTOMIZE THESE SELECTORS ---
        # Record your flow with: playwright codegen --save-storage auth.json admin.skillwill.com
        # Then replace the selectors below with the ones from your recording.

        # Example: find all student submission rows
        # rows = page.locator("CSS_SELECTOR_FOR_SUBMISSION_ROWS").all()
        rows = page.locator("[data-student-submission]").all()

        for row in rows:
            student_name = row.locator("[data-student-name]").inner_text().strip()
            safe_name = student_name.replace(" ", "_")

            # Click to open submission detail / trigger download
            download_link = row.locator("[data-download-link]")
            with page.expect_download() as download_info:
                download_link.click()
            download = download_info.value

            ext = Path(download.suggested_filename).suffix or ".pdf"
            file_path = dest / f"{safe_name}{ext}"
            download.save_as(str(file_path))

            submission_url = row.locator("a").first.get_attribute("href") or ""

            manifest.append({
                "student_name": student_name,
                "file_path": str(file_path),
                "submission_url": submission_url,
            })

        browser.close()

    MANIFEST_FILE.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def upload_feedback(
    feedback_dir: Path | None = None,
    headless: bool = False,
    dry_run: bool = False,
) -> list[dict]:
    """
    Upload feedback comments back to each student's submission page.

    Reads the manifest to know which URL corresponds to which student,
    then reads their feedback JSON file and pastes the feedback text
    into the comment field.

    CUSTOMIZE the selectors for your platform's comment form.
    """
    fb_dir = feedback_dir or FEEDBACK_DIR
    if not MANIFEST_FILE.exists():
        raise FileNotFoundError("No manifest.json found. Run download first.")

    manifest = json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
    results = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        context = browser.new_context(
            storage_state=str(AUTH_FILE) if AUTH_FILE.exists() else None,
        )
        page = context.new_page()

        for entry in manifest:
            student_name = entry["student_name"]
            submission_url = entry["submission_url"]
            safe_name = student_name.replace(" ", "_")

            feedback_file = fb_dir / f"{safe_name}.json"
            if not feedback_file.exists():
                results.append({"student": student_name, "status": "skipped", "reason": "no feedback file"})
                continue

            feedback_data = json.loads(feedback_file.read_text(encoding="utf-8"))
            feedback_text = feedback_data.get("feedback", "")
            if not feedback_text:
                results.append({"student": student_name, "status": "skipped", "reason": "empty feedback"})
                continue

            if dry_run:
                results.append({"student": student_name, "status": "dry_run", "feedback_preview": feedback_text[:100]})
                continue

            full_url = submission_url if submission_url.startswith("http") else SKILLWILL_URL + submission_url
            page.goto(full_url, wait_until="networkidle")

            # --- CUSTOMIZE THESE SELECTORS ---
            # Replace with actual selectors from your platform's comment form.
            comment_field = page.locator("[data-comment-field], textarea.comment, #feedback-text")
            comment_field.fill(feedback_text)

            submit_btn = page.locator("[data-submit-feedback], button[type='submit']")
            submit_btn.click()
            page.wait_for_load_state("networkidle")

            results.append({"student": student_name, "status": "uploaded"})
            time.sleep(1)

        browser.close()

    return results


def load_manifest() -> list[dict]:
    if not MANIFEST_FILE.exists():
        return []
    return json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
