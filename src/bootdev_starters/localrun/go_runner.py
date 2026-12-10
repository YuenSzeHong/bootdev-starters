"""Local runner for Go lessons."""

from __future__ import annotations

from pathlib import Path

from ..languages import Language, go_command, go_sources, version_of
from .common import (
    CheckResult,
    RunOutcome,
    combined_output,
    lesson_copy,
    patch_once,
    run_process,
)


def checks(directory: Path, language: Language, needs_tests: bool) -> list[CheckResult]:
    binary = go_command()
    version = version_of([binary, "version"]) if binary else None
    return [
        CheckResult(
            "Go",
            binary is not None,
            version or "not found",
            "" if binary else language.install_hint,
        )
    ]


def run_output(directory: Path, language: Language) -> RunOutcome:
    binary = go_command()
    if binary is None:
        raise RuntimeError(language.install_hint)
    sources = go_sources(directory)
    if not sources:
        raise RuntimeError(f"No Go source files were found in {directory}")
    command = [binary, "run", *(str(path) for path in sources)]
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
    binary = go_command()
    if binary is None:
        raise RuntimeError(language.install_hint)
    with lesson_copy(directory, lesson) as copy:
        test_files = sorted(copy.glob("*_test.go"))
        if not test_files:
            raise RuntimeError(f"No Go test file was found in {directory}")
        if not include_submit:
            for test_file in test_files:
                patch_once(
                    test_file,
                    r"var withSubmit = true",
                    "var withSubmit = false",
                )
        if not (copy / "go.mod").is_file():
            (copy / "go.mod").write_text(
                "module bootdevlesson\n\ngo 1.21\n", encoding="utf-8"
            )
        command = [binary, "test", "."]
        result = run_process(command, cwd=copy)
        return RunOutcome(
            ok=result.returncode == 0,
            stdout=combined_output(result),
            command=command,
        )
