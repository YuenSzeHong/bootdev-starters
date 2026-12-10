"""Run code lessons locally, split by language.

Each language has its own runner module (``python_runner``, ``go_runner``,
``typescript_runner``, ``c_runner``, ``rust_runner``) providing ``checks``,
``run_output`` and ``run_tests``. SQL, shell submission, GitHub checks and
the official-CLI bridge live in their own modules too. This package only
dispatches by language and re-exports the names other modules import.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ..api import lesson_payload
from ..content import print_free_lesson_notice, print_local_progress_notice
from ..languages import Language
from . import c_runner, go_runner, python_runner, rust_runner, typescript_runner
from .cli_lesson import run_cli
from .common import (
    CheckResult,
    RunOutcome,
    code_data,
    language_of,
    output_matches,
    print_output_diff,
    prog_lang,
    submit_lesson_result,
)
from .doctor import command_doctor, doctor_checks, doctor_lesson
from .github_runner import repository_url, run_github
from .shell_runner import (
    capture_shell_commands,
    command_matches,
    detect_shell_runtime,
    match_shell_checks,
    submit_shell_lesson,
)
from .sql_runner import SQL_API_URL, sql_api, sql_code, sql_command
from .typescript_runner import typescript_typecheck

__all__ = [
    "SQL_API_URL",
    "CheckResult",
    "RunOutcome",
    "capture_shell_commands",
    "code_data",
    "command_doctor",
    "command_matches",
    "command_run",
    "detect_shell_runtime",
    "doctor_checks",
    "doctor_lesson",
    "language_of",
    "match_shell_checks",
    "output_matches",
    "print_output_diff",
    "prog_lang",
    "repository_url",
    "run_cli",
    "run_code_lesson",
    "run_code_output",
    "run_github",
    "run_tests",
    "sql_api",
    "sql_code",
    "sql_command",
    "submit_lesson_result",
    "submit_shell_lesson",
    "typescript_typecheck",
]

_RUNNERS = {
    "py": python_runner,
    "go": go_runner,
    "ts": typescript_runner,
    "js": typescript_runner,
    "c": c_runner,
    "rs": rust_runner,
}


def _runner_for(language: Language):
    runner = _RUNNERS.get(language.code)
    if runner is None:
        raise RuntimeError(f"Running {language.name} lessons is not supported yet")
    return runner


def run_code_output(args: object, lesson: dict) -> int:
    language = language_of(lesson)
    directory = Path(getattr(args, "directory", ".")).expanduser().resolve()
    outcome = _runner_for(language).run_output(directory, language)
    if outcome.handled:
        print_local_progress_notice()
        return 1
    if outcome.stderr:
        print(outcome.stderr, end="", file=sys.stderr)
    output = outcome.stdout
    if output:
        print(output, end="")

    expected = code_data(lesson).get("codeExpectedOutput")
    ok = outcome.ok
    if isinstance(expected, str) and expected:
        if not output_matches(expected, output):
            ok = False
            print("Output does not match the expected output.")
            print_output_diff(expected, output)
        else:
            print("Output matches the expected output.")
    elif ok:
        print("Program finished successfully.")

    if not ok:
        print_local_progress_notice()
        return 1
    if getattr(args, "submit", False):
        return submit_lesson_result(
            args,
            lesson,
            input_text=outcome.stdout,
            directory=directory,
        )
    print_local_progress_notice()
    return 0


def run_tests(args: object, lesson: dict) -> int:
    language = language_of(lesson)
    directory = Path(getattr(args, "directory", ".")).expanduser().resolve()
    include_submit = bool(getattr(args, "all", False) or getattr(args, "submit", False))
    outcome = _runner_for(language).run_tests(
        directory, language, lesson, include_submit
    )
    if outcome.handled:
        print_local_progress_notice()
        return 1
    output = outcome.stdout
    if output:
        print(output, end="" if output.endswith("\n") else "\n")
    if outcome.ok:
        print("Tests passed.")
    else:
        print("Tests failed.")
    if not outcome.ok:
        print_local_progress_notice()
        return 1
    if getattr(args, "submit", False):
        return submit_lesson_result(
            args,
            lesson,
            input_text=outcome.stdout,
            directory=directory,
        )
    print_local_progress_notice()
    return 0


def run_code_lesson(args: argparse.Namespace) -> int:
    lesson = lesson_payload(str(args.lesson))
    print_free_lesson_notice(lesson)
    lesson_type = lesson.get("type")
    if lesson_type == "type_code":
        return run_code_output(args, lesson)
    if lesson_type == "type_code_tests":
        return run_tests(args, lesson)
    if lesson_type == "type_code_sql":
        return sql_command(args, lesson)
    if lesson_type == "type_github_checks":
        return run_github(args, lesson)
    if lesson_type == "type_cli":
        return run_cli(args, lesson)
    if lesson_type == "type_shell":
        if getattr(args, "submit", False):
            return submit_shell_lesson(args, lesson)
        raise RuntimeError(
            f"Use 'bootdev-starters shell {args.lesson}' for an "
            "interactive shell lesson; add --submit --command to submit results."
        )
    raise RuntimeError(
        f"{lesson_type} lessons do not use the code runner; use the matching "
        "choice, text, or interview command"
    )


def command_run(args: argparse.Namespace) -> int:
    return run_code_lesson(args)
