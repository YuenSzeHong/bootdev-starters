"""Local runner for Python lessons (pytest based test lessons)."""

from __future__ import annotations

from pathlib import Path

from ..languages import (
    Language,
    pytest_command,
    python_available,
    python_command,
    source_file,
)
from .common import (
    CheckResult,
    RunOutcome,
    combined_output,
    display_command,
    lesson_copy,
    run_process,
)


def checks(directory: Path, language: Language, needs_tests: bool) -> list[CheckResult]:
    result: list[CheckResult] = []
    available, detail = python_available(directory)
    result.append(
        CheckResult(
            "Python",
            available,
            detail,
            "" if available else language.install_hint,
        )
    )
    if needs_tests:
        command = pytest_command(directory)
        result.append(
            CheckResult(
                "pytest",
                command is not None,
                display_command(command) if command else "not found",
                ""
                if command
                else (
                    "python3 -m pip install --user pytest, or install uv "
                    "from https://docs.astral.sh/uv/"
                ),
            )
        )
    return result


def run_output(directory: Path, language: Language) -> RunOutcome:
    entry = source_file(directory, language, tests=False)
    if entry is None:
        raise RuntimeError(f"No Python entry file was found in {directory}")
    command = [*python_command(directory), str(entry)]
    result = run_process(command, cwd=directory)
    return RunOutcome(
        ok=result.returncode == 0,
        stdout=result.stdout or "",
        stderr=result.stderr or "",
        command=command,
    )


def run_tests(
    directory: Path, language: Language, lesson: dict, include_submit: bool
) -> RunOutcome:
    pytest = pytest_command(directory)
    if pytest is None:
        raise RuntimeError(
            "pytest is required for Python test lessons; install it with "
            "'python3 -m pip install --user pytest' or install uv"
        )
    with lesson_copy(directory, lesson) as copy:
        test = source_file(copy, language, tests=True)
        if test is None:
            raise RuntimeError(f"No Python test file was found in {directory}")
        configs = ("pytest.ini", "pyproject.toml", "tox.ini", "setup.cfg")
        if not any((copy / name).is_file() for name in configs):
            (copy / "pytest.ini").write_text(
                "[pytest]\nmarkers =\n    submit: submit-only cases\n",
                encoding="utf-8",
            )
        command = [*pytest, "-q"]
        if not include_submit:
            command.extend(["-m", "not submit"])
        command.append(str(test.relative_to(copy)))
        result = run_process(command, cwd=copy)
        return RunOutcome(
            ok=result.returncode == 0,
            stdout=combined_output(result),
            command=command,
        )
