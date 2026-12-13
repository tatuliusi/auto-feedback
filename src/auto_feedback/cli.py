from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

import click
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from auto_feedback.config import (
    FEEDBACK_DIR,
    GEMINI_API_KEY,
    SUBMISSIONS_DIR,
)
from auto_feedback.grader import build_prompt, grade_submission
from auto_feedback.browser import (
    download_submissions,
    load_manifest,
    save_auth,
    upload_feedback,
)

console = Console()


@click.group()
def main():
    """Auto-feedback: automated homework grading pipeline."""
    pass


@main.command()
def login():
    """Open a browser to log in and save session for later automation."""
    console.print("[bold]Opening browser for login...[/bold]")
    console.print("Log in to the platform, then come back here and press Enter.")
    save_auth()
    console.print("[green]Session saved to auth.json[/green]")


@main.command()
@click.argument("assignment_url")
@click.option("--headless", is_flag=True, help="Run browser in headless mode")
@click.option("--out", type=click.Path(), default=None, help="Download directory")
def download(assignment_url: str, headless: bool, out: str | None):
    """Download all student submissions from an assignment page."""
    dest = Path(out) if out else SUBMISSIONS_DIR
    console.print(f"[bold]Downloading submissions from:[/bold] {assignment_url}")
    manifest = download_submissions(assignment_url, headless=headless, download_dir=dest)
    console.print(f"[green]Downloaded {len(manifest)} submissions to {dest}[/green]")


@main.command()
@click.option("--homework", "-hw", required=True, type=click.Path(exists=True), help="Path to homework .md file")
@click.option("--dir", "submissions_dir", type=click.Path(exists=True), default=None, help="Submissions directory")
@click.option("--api-key", default=None, help="Gemini API key (or set GEMINI_API_KEY)")
@click.option("--model", default=None, help="Gemini model name")
@click.option("--out", type=click.Path(), default=None, help="Feedback output directory")
def grade(homework: str, submissions_dir: str | None, api_key: str | None, model: str | None, out: str | None):
    """Grade all submissions using Gemini vision."""
    hw_path = Path(homework)
    sub_dir = Path(submissions_dir) if submissions_dir else SUBMISSIONS_DIR
    fb_dir = Path(out) if out else FEEDBACK_DIR
    fb_dir.mkdir(parents=True, exist_ok=True)

    key = api_key or GEMINI_API_KEY
    if not key:
        console.print("[red]No API key. Set GEMINI_API_KEY or pass --api-key.[/red]")
        raise SystemExit(1)

    hw_text = hw_path.read_text(encoding="utf-8")
    rubric, expected_output, description = _parse_homework(hw_text)
    prompt = build_prompt(description, rubric, expected_output)

    files = sorted(
        f for f in sub_dir.iterdir()
        if f.suffix.lower() in (".pdf", ".docx", ".doc")
    )

    if not files:
        console.print(f"[yellow]No PDF/DOCX files found in {sub_dir}[/yellow]")
        return

    console.print(f"[bold]Grading {len(files)} submissions with Gemini...[/bold]")

    for i, file_path in enumerate(files, 1):
        console.print(f"  [{i}/{len(files)}] {file_path.name}...", end=" ")
        try:
            result = grade_submission(file_path, prompt, api_key=key, model=model)
            out_file = fb_dir / f"{file_path.stem}.json"
            out_file.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            total = result.get("scores", {}).get("total", "?")
            console.print(f"[green]done ({total} pts)[/green]")
        except Exception as e:
            console.print(f"[red]error: {e}[/red]")


@main.command()
@click.option("--dir", "feedback_dir", type=click.Path(exists=True), default=None, help="Feedback directory")
def review(feedback_dir: str | None):
    """Interactively review generated feedback before uploading."""
    fb_dir = Path(feedback_dir) if feedback_dir else FEEDBACK_DIR
    files = sorted(fb_dir.glob("*.json"))

    if not files:
        console.print("[yellow]No feedback files found.[/yellow]")
        return

    console.print(f"[bold]Reviewing {len(files)} feedback files.[/bold]")
    console.print("Commands: [Enter] approve, [e] edit, [s] skip, [q] quit\n")

    for i, fb_file in enumerate(files, 1):
        data = json.loads(fb_file.read_text(encoding="utf-8"))

        if "error" in data:
            console.print(f"[{i}/{len(files)}] [red]{fb_file.stem} — ERROR: {data['error']}[/red]")
            continue

        scores = data.get("scores", {})
        feedback_text = data.get("feedback", "")

        table = Table(title=f"[{i}/{len(files)}] {fb_file.stem}", show_header=True)
        table.add_column("Criterion", style="cyan")
        table.add_column("Score", style="bold")
        for k, v in scores.items():
            table.add_row(k, str(v))
        console.print(table)
        console.print(Panel(feedback_text, title="Feedback", border_style="green"))

        action = console.input("[Enter=approve / e=edit / s=skip / q=quit] > ").strip().lower()

        if action == "q":
            console.print("[yellow]Review stopped.[/yellow]")
            break
        elif action == "e":
            edited = _edit_in_editor(feedback_text)
            if edited != feedback_text:
                data["feedback"] = edited
                fb_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
                console.print("[green]Feedback updated.[/green]")
        elif action == "s":
            console.print("[dim]Skipped.[/dim]")
            continue
        else:
            console.print("[green]Approved.[/green]")


@main.command()
@click.option("--dir", "feedback_dir", type=click.Path(exists=True), default=None, help="Feedback directory")
@click.option("--headless", is_flag=True, help="Run browser in headless mode")
@click.option("--dry-run", is_flag=True, help="Show what would be uploaded without submitting")
def upload(feedback_dir: str | None, headless: bool, dry_run: bool):
    """Upload feedback comments back to the platform."""
    fb_dir = Path(feedback_dir) if feedback_dir else FEEDBACK_DIR
    console.print("[bold]Uploading feedback to platform...[/bold]")
    results = upload_feedback(feedback_dir=fb_dir, headless=headless, dry_run=dry_run)

    for r in results:
        status = r["status"]
        name = r["student"]
        if status == "uploaded":
            console.print(f"  [green]✓[/green] {name}")
        elif status == "dry_run":
            console.print(f"  [dim]○[/dim] {name} (dry run)")
        else:
            console.print(f"  [yellow]–[/yellow] {name}: {r.get('reason', '')}")

    uploaded = sum(1 for r in results if r["status"] in ("uploaded", "dry_run"))
    console.print(f"\n[bold]{uploaded}/{len(results)} processed.[/bold]")


@main.command()
@click.argument("assignment_url")
@click.option("--homework", "-hw", required=True, type=click.Path(exists=True))
@click.option("--api-key", default=None)
@click.option("--model", default=None)
@click.option("--headless", is_flag=True)
def run(assignment_url: str, homework: str, api_key: str | None, model: str | None, headless: bool):
    """Full pipeline: download → grade → review → upload."""
    ctx = click.get_current_context()

    console.print("\n[bold]═══ STEP 1: DOWNLOAD ═══[/bold]")
    ctx.invoke(download, assignment_url=assignment_url, headless=headless, out=None)

    console.print("\n[bold]═══ STEP 2: GRADE ═══[/bold]")
    ctx.invoke(grade, homework=homework, submissions_dir=None, api_key=api_key, model=model, out=None)

    console.print("\n[bold]═══ STEP 3: REVIEW ═══[/bold]")
    ctx.invoke(review, feedback_dir=None)

    if click.confirm("\nUpload all approved feedback?"):
        console.print("\n[bold]═══ STEP 4: UPLOAD ═══[/bold]")
        ctx.invoke(upload, feedback_dir=None, headless=headless, dry_run=False)


def _parse_homework(text: str) -> tuple[str, str, str]:
    """Extract rubric, expected output, and description from homework markdown."""
    rubric = ""
    expected_output = ""
    description = ""

    lines = text.split("\n")

    # Extract description (text between ## აღწერა and next ##)
    in_desc = False
    desc_lines = []
    for line in lines:
        if line.strip().startswith("## აღწერა"):
            in_desc = True
            continue
        if in_desc and line.strip().startswith("## "):
            break
        if in_desc:
            desc_lines.append(line)
    description = "\n".join(desc_lines).strip()

    # Extract rubric (the scoring table)
    in_rubric = False
    rubric_lines = []
    for line in lines:
        if "შეფასების კრიტერიუმ" in line:
            in_rubric = True
            continue
        if in_rubric and line.strip().startswith("---"):
            if rubric_lines:
                break
            continue
        if in_rubric and line.strip().startswith("|"):
            rubric_lines.append(line)
        elif in_rubric and line.strip() == "" and rubric_lines:
            break
    rubric = "\n".join(rubric_lines).strip()

    # Extract all expected output blocks
    in_code = False
    output_blocks = []
    current_block = []
    for line in lines:
        if line.strip() == "```" and in_code:
            output_blocks.append("\n".join(current_block))
            current_block = []
            in_code = False
        elif in_code:
            current_block.append(line)
        if "მოსალოდნელი შედეგი" in line:
            in_code = False
        if line.strip().startswith("```") and not in_code:
            in_code = True
            current_block = []

    expected_output = "\n---\n".join(output_blocks)

    return rubric, expected_output, description


def _edit_in_editor(text: str) -> str:
    editor = os.environ.get("EDITOR", "nano")
    with tempfile.NamedTemporaryFile(suffix=".txt", mode="w", delete=False, encoding="utf-8") as f:
        f.write(text)
        f.flush()
        subprocess.run([editor, f.name])
        return Path(f.name).read_text(encoding="utf-8")
