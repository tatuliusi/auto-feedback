from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

import click
from rich.console import Console
from rich.panel import Panel

from auto_feedback.config import GEMINI_API_KEY
from auto_feedback.grader import build_prompt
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
@click.option("--homework", "-hw", required=True, type=click.Path(exists=True), help="Path to homework .md file")
@click.option("--module", "-m", default=DEFAULT_MODULE, help="Module name on the platform")
@click.option("--group", "-g", default=DEFAULT_GROUP, help="Group name on the platform")
@click.option("--api-key", default=None, help="Gemini API key (or set GEMINI_API_KEY)")
@click.option("--model", default=None, help="Gemini model name")
def run(homework: str, module: str, group: str, api_key: str | None, model: str | None):
    """
    Process all students one by one: open submission, grade with Gemini,
    review feedback, paste and submit.
    """
    key = api_key or GEMINI_API_KEY
    if not key:
        console.print("[red]No API key. Set GEMINI_API_KEY or pass --api-key.[/red]")
        raise SystemExit(1)

    hw_path = Path(homework)
    hw_text = hw_path.read_text(encoding="utf-8")
    rubric, expected_output, description = _parse_homework(hw_text)
    prompt = build_prompt(description, rubric, expected_output)

    console.print(f"[bold]Homework:[/bold] {hw_path.name}")
    console.print(f"[bold]Module:[/bold] {module}")
    console.print(f"[bold]Group:[/bold] {group}\n")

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
            edited = _edit_in_editor(feedback)
            console.print("[green]Edited. Pasting...[/green]")
            return edited
        else:
            console.print("[green]Pasting...[/green]")
            return feedback

    try:
        results = process_students(
            module_name=module,
            group_name=group,
            prompt=prompt,
            api_key=key,
            model=model,
            on_feedback=on_feedback,
        )
    except KeyboardInterrupt:
        console.print("\n[yellow]Stopped by user.[/yellow]")
        return

    console.print(f"\n[bold]{'=' * 50}[/bold]")
    submitted = sum(1 for r in results if r["status"] == "submitted")
    skipped = sum(1 for r in results if r["status"] == "skipped")
    errors = sum(1 for r in results if r["status"] == "error")
    no_sub = sum(1 for r in results if r["status"] == "no_submission")
    console.print(f"[green]Submitted:[/green] {submitted}")
    if skipped:
        console.print(f"[yellow]Skipped:[/yellow] {skipped}")
    if no_sub:
        console.print(f"[dim]No submission:[/dim] {no_sub}")
    if errors:
        console.print(f"[red]Errors:[/red] {errors}")


@main.command()
@click.argument("pdf_path", type=click.Path(exists=True))
@click.option("--homework", "-hw", required=True, type=click.Path(exists=True), help="Path to homework .md file")
@click.option("--api-key", default=None, help="Gemini API key (or set GEMINI_API_KEY)")
@click.option("--model", default=None, help="Gemini model name")
def grade_file(pdf_path: str, homework: str, api_key: str | None, model: str | None):
    """Grade a single PDF file (for testing without browser automation)."""
    from auto_feedback.grader import grade_pdf

    key = api_key or GEMINI_API_KEY
    if not key:
        console.print("[red]No API key. Set GEMINI_API_KEY or pass --api-key.[/red]")
        raise SystemExit(1)

    hw_path = Path(homework)
    hw_text = hw_path.read_text(encoding="utf-8")
    rubric, expected_output, description = _parse_homework(hw_text)
    prompt = build_prompt(description, rubric, expected_output)

    pdf_bytes = Path(pdf_path).read_bytes()
    console.print(f"[bold]Grading {pdf_path}...[/bold]")
    feedback = grade_pdf(pdf_bytes, prompt, api_key=key, model=model)
    console.print(Panel(feedback, title="Feedback", border_style="green"))


def _parse_homework(text: str) -> tuple[str, str, str]:
    """Extract rubric, expected output, and description from homework markdown."""
    lines = text.split("\n")

    desc_lines = []
    in_desc = False
    for line in lines:
        if line.strip().startswith("## აღწერა"):
            in_desc = True
            continue
        if in_desc and line.strip().startswith("## "):
            break
        if in_desc:
            desc_lines.append(line)
    description = "\n".join(desc_lines).strip()

    rubric_lines = []
    in_rubric = False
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
