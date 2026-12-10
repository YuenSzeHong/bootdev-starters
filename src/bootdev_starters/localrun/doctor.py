"""``doctor`` command: starter-file and toolchain checks per lesson type."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ..api import lesson_payload
from ..content import starter_files
from ..languages import find_executable
from . import c_runner, go_runner, python_runner, rust_runner, typescript_runner
from .common import CheckResult, language_of
from .shell_runner import detect_shell_runtime
from .sql_runner import SQL_API_URL

_LANGUAGE_CHECKS = {
    "py": python_runner.checks,
    "go": go_runner.checks,
    "ts": typescript_runner.checks,
    "js": typescript_runner.checks,
    "c": c_runner.checks,
    "rs": rust_runner.checks,
}


def doctor_checks(lesson: dict, directory: Path) -> list[CheckResult]:
    checks: list[CheckResult] = []
    lesson_type = lesson.get("type")

    files = starter_files(lesson)
    missing = [
        str(file.get("name"))
        for file in files
        if isinstance(file.get("name"), str)
        and not (directory / str(file["name"])).is_file()
    ]
    checks.append(
        CheckResult(
            name="Starter files",
            ok=not missing,
            detail=(
                f"{len(files)} file(s) present"
                if not missing
                else "missing: " + ", ".join(missing)
            ),
            hint=(
                ""
                if not missing
                else f"bootdev-starters lesson {lesson.get('uuid')} --force"
            ),
        )
    )

    if lesson_type in {"type_code", "type_code_tests"}:
        try:
            language = language_of(lesson)
        except RuntimeError as error:
            checks.append(CheckResult("Language", False, str(error)))
            return checks
        needs_tests = lesson_type == "type_code_tests"
        check_fn = _LANGUAGE_CHECKS.get(language.code)
        if check_fn is not None:
            checks.extend(check_fn(directory, language, needs_tests))
    elif lesson_type == "type_code_sql":
        checks.append(
            CheckResult(
                "SQL runner",
                True,
                f"Boot.dev SQL API ({SQL_API_URL})",
            )
        )
    elif lesson_type == "type_shell":
        runtime = detect_shell_runtime("auto")
        checks.append(
            CheckResult(
                "Linux runtime",
                runtime is not None,
                runtime or "not found",
                ""
                if runtime
                else "Install Docker or Podman, or use Linux/WSL2",
            )
        )
    elif lesson_type == "type_cli":
        binary = find_executable("bootdev")
        checks.append(
            CheckResult(
                "Official bootdev CLI",
                binary is not None,
                binary or "not found",
                ""
                if binary
                else "Install it from https://github.com/bootdotdev/bootdev",
            )
        )
    return checks


def doctor_lesson(args: argparse.Namespace) -> int:
    lesson = lesson_payload(str(args.lesson))
    directory = Path(getattr(args, "directory", ".")).expanduser().resolve()
    checks = doctor_checks(lesson, directory)
    ok = all(check.ok for check in checks)

    if getattr(args, "json", False):
        print(
            json.dumps(
                {
                    "lesson": lesson.get("uuid"),
                    "title": lesson.get("title"),
                    "type": lesson.get("type"),
                    "directory": str(directory),
                    "ok": ok,
                    "checks": [check.__dict__ for check in checks],
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0 if ok else 1

    print(f"Lesson: {lesson.get('title', lesson.get('slug'))} ({lesson.get('type')})")
    print(f"Directory: {directory}")
    for check in checks:
        print(f"[{'x' if check.ok else ' '}] {check.name}: {check.detail}")
        if not check.ok and check.hint:
            print(f"      {check.hint}")
    if ok:
        print("Ready to run.")
    else:
        print("Missing required tools or files; fix the items above and retry.")
    return 0 if ok else 1


def command_doctor(args: argparse.Namespace) -> int:
    return doctor_lesson(args)
