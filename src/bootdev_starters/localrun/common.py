"""Shared helpers for the per-language local runners."""

from __future__ import annotations

import difflib
import json
import re
import shutil
import subprocess
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from ..auth import Session
from ..content import lesson_files
from ..languages import Language, language_for
from ..submit import build_payload, describe_event, submission_body, submit_lesson

COPY_IGNORE = shutil.ignore_patterns(
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "target",
    "__pycache__",
    "*.pyc",
    ".bootdev-*",
)


@dataclass
class CheckResult:
    name: str
    ok: bool
    detail: str
    hint: str = ""


@dataclass
class RunOutcome:
    """Result of one language runner invocation."""

    ok: bool
    stdout: str = ""
    stderr: str = ""
    command: list[str] = field(default_factory=list)
    # True when the runner already printed its output (for example a
    # TypeScript type-check failure); the dispatcher must not print again.
    handled: bool = False


def code_data(lesson: dict) -> dict:
    lesson_type = lesson.get("type")
    preferred = {
        "type_code": "lessonDataCodeOutput",
        "type_code_tests": "lessonDataCodeTests",
        "type_code_sql": "lessonDataCodeSQL",
    }.get(lesson_type)
    if preferred:
        value = lesson.get(preferred)
        if isinstance(value, dict):
            return value
    for name, value in lesson.items():
        if name.startswith("lessonData") and isinstance(value, dict):
            if "progLang" in value or "starterFiles" in value:
                return value
    raise RuntimeError(f"Lesson {lesson.get('slug', lesson.get('uuid'))} has no code data")


def prog_lang(lesson: dict) -> str:
    value = code_data(lesson).get("progLang")
    if not isinstance(value, str) or not value:
        raise RuntimeError("This lesson does not declare a programming language")
    return value


def language_of(lesson: dict) -> Language:
    language = language_for(prog_lang(lesson))
    if language is None:
        value = prog_lang(lesson)
        raise RuntimeError(f"No local runner is available for progLang={value!r}")
    return language


def run_process(
    command: list[str],
    *,
    cwd: Path,
    timeout: float = 300.0,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            command,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
            check=False,
        )
    except FileNotFoundError as error:
        raise RuntimeError(
            f"Required tool is not installed: {command[0]}"
        ) from error
    except subprocess.TimeoutExpired as error:
        raise RuntimeError(
            f"Command timed out after {int(timeout)}s: {' '.join(command)}"
        ) from error


def display_command(command: list[str]) -> str:
    return " ".join(command)


def combined_output(result: subprocess.CompletedProcess[str]) -> str:
    return (result.stdout or "") + (result.stderr or "")


def inject_harness_files(directory: Path, lesson: dict) -> None:
    """Write hidden test-harness files from the lesson into a local copy."""
    for entry in lesson_files(lesson, include_hidden=True):
        if entry.get("isHidden") is not True:
            continue
        name = entry.get("name")
        content = entry.get("content")
        if not isinstance(name, str) or Path(name).name != name:
            continue
        if not isinstance(content, str):
            continue
        (directory / name).write_text(content, encoding="utf-8")


@contextmanager
def lesson_copy(directory: Path, lesson: dict | None = None) -> Generator[Path]:
    with tempfile.TemporaryDirectory(prefix="bootdev-starters-") as temporary:
        target = Path(temporary) / "lesson"
        shutil.copytree(directory, target, ignore=COPY_IGNORE)
        if lesson is not None:
            inject_harness_files(target, lesson)
        yield target


def patch_once(path: Path, pattern: str, replacement: str) -> None:
    text = path.read_text(encoding="utf-8")
    updated, count = re.subn(pattern, replacement, text, count=1)
    if count:
        path.write_text(updated, encoding="utf-8")


def output_matches(expected: str, actual: str) -> bool:
    return expected.rstrip() == actual.rstrip()


def print_output_diff(expected: str, actual: str) -> None:
    diff = difflib.unified_diff(
        expected.splitlines(),
        actual.splitlines(),
        fromfile="expected",
        tofile="actual",
        lineterm="",
    )
    text = "\n".join(diff)
    if text:
        print(text)


def submit_lesson_result(
    args: object,
    lesson: dict,
    *,
    input_text: str | None = None,
    directory: Path | None = None,
    shell_results: list[dict] | None = None,
    sql_result: dict | None = None,
) -> int:
    payload = build_payload(
        lesson,
        input_text=input_text,
        directory=directory,
        shell_results=shell_results,
        sql_result=sql_result,
    )
    body = submission_body(lesson, payload)
    if getattr(args, "dry_run", False):
        print(json.dumps(body, indent=2, ensure_ascii=False))
        return 0
    if getattr(args, "anonymous", False):
        raise RuntimeError("Submissions require a login; remove --anonymous.")
    if getattr(args, "no_submit", False):
        raise RuntimeError("Submitting is disabled by --no-submit.")
    session = Session.open(getattr(args, "config", None), require=True)
    if session is None:
        raise RuntimeError("A Boot.dev login is required to submit.")
    with session:
        event = submit_lesson(session, lesson, body)
    print(describe_event(event))
    return 1 if event.get("resultSlug") in {"failure", "system-error"} else 0
