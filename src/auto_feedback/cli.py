from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

import click
from rich.console import Console
from rich.panel import Panel

from auto_feedback.config import GEMINI_API_KEY, PROMPTS_DIR
from auto_feedback.browser import process_students, save_auth

console = Console()

DEFAULT_MODULE = "Python მონაცემთა ანალიზი"
DEFAULT_GROUP = "ჯგუფი 2 (26-2"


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
@click.option("--homework", "-hw", default=None, help="Filter by homework name (e.g. 'კვირა 2 დავალება 3')")
@click.option("--module", "-m", default=DEFAULT_MODULE, help="Module name on the platform")
@click.option("--group", "-g", default=DEFAULT_GROUP, help="Group name on the platform")
@click.option("--api-key", default=None, help="Gemini API key (or set GEMINI_API_KEY)")
@click.option("--model", default=None, help="Gemini model name")
def run(homework: str | None, module: str, group: str, api_key: str | None, model: str | None):
    """
    Process all students one by one: open submission, grade with Gemini,
    review feedback, paste and submit.
    """
    key = api_key or GEMINI_API_KEY
    if not key:
        console.print("[red]No API key. Set GEMINI_API_KEY or pass --api-key.[/red]")
        raise SystemExit(1)

    prompt = (PROMPTS_DIR / "grade.txt").read_text(encoding="utf-8")

    console.print(f"[bold]Module:[/bold] {module}")
    console.print(f"[bold]Group:[/bold] {group}")
    if homework:
        console.print(f"[bold]Homework:[/bold] {homework}")
    console.print()

    def on_feedback(student_name: str, feedback: str, page) -> str | None:
        console.print(f"\n[bold cyan]{'=' * 50}[/bold cyan]")
        console.print(f"[bold]Student:[/bold] {student_name}")
        console.print(Panel(feedback, title="Generated Feedback", border_style="green"))
        console.print("[dim]Enter=paste & submit / e=edit / s=skip / q=quit[/dim]")

        action = console.input("> ").strip().lower()

        if action == "q":
            raise KeyboardInterrupt()
        elif action == "s":
            console.print("[yellow]Skipped.[/yellow]")
            return None
        elif action == "e":
            try:
                edited = _edit_in_editor(feedback)
                console.print("[green]Edited. Pasting...[/green]")
                return edited
            except Exception as e:
                console.print(f"[red]Editor error: {e}. Using original feedback.[/red]")
                return feedback
        else:
            console.print("[green]Pasting...[/green]")
            return feedback

    try:
        results = process_students(
            module_name=module,
            group_name=group,
            prompt=prompt,
            homework_name=homework,
            api_key=key,
            model=model,
            on_feedback=on_feedback,
        )
    except KeyboardInterrupt:
        console.print("\n[yellow]Stopped by user.[/yellow]")
        return

    console.print(f"\n[bold]{'=' * 50}[/bold]")
    submitted = sum(1 for r in results if r["status"] == "submitted")
    already = sum(1 for r in results if r["status"] == "already_done")
    skipped = sum(1 for r in results if r["status"] == "skipped")
    errors = sum(1 for r in results if r["status"] == "error")
    no_sub = sum(1 for r in results if r["status"] == "no_submission")
    console.print(f"[green]Submitted:[/green] {submitted}")
    if already:
        console.print(f"[dim]Already had feedback:[/dim] {already}")
    if skipped:
        console.print(f"[yellow]Skipped:[/yellow] {skipped}")
    if no_sub:
        console.print(f"[dim]No submission:[/dim] {no_sub}")
    if errors:
        console.print(f"[red]Errors:[/red] {errors}")


@main.command()
@click.argument("file_path", type=click.Path(exists=True))
@click.option("--api-key", default=None, help="Gemini API key (or set GEMINI_API_KEY)")
@click.option("--model", default=None, help="Gemini model name")
def grade_file(file_path: str, api_key: str | None, model: str | None):
    """Grade a single PDF file (for testing without browser automation)."""
    from auto_feedback.grader import grade_pdf

    key = api_key or GEMINI_API_KEY
    if not key:
        console.print("[red]No API key. Set GEMINI_API_KEY or pass --api-key.[/red]")
        raise SystemExit(1)

    prompt = (PROMPTS_DIR / "grade.txt").read_text(encoding="utf-8")
    pdf_bytes = Path(file_path).read_bytes()
    console.print(f"[bold]Grading {file_path}...[/bold]")
    feedback = grade_pdf(pdf_bytes, prompt, api_key=key, model=model)
    console.print(Panel(feedback, title="Feedback", border_style="green"))


def _edit_in_editor(text: str) -> str:
    tmp = Path(tempfile.mktemp(suffix=".txt"))
    tmp.write_text(text, encoding="utf-8")
    editor = os.environ.get("EDITOR", "nano")
    subprocess.run([editor, str(tmp)])
    edited = tmp.read_text(encoding="utf-8")
    tmp.unlink(missing_ok=True)
    return edited
