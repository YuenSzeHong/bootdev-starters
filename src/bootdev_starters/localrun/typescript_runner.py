"""Local runners for TypeScript and JavaScript lessons."""

from __future__ import annotations

from pathlib import Path

from ..languages import (
    Language,
    javascript_command,
    source_file,
    typescript_checker,
    typescript_command,
    version_of,
)
from .common import (
    CheckResult,
    RunOutcome,
    combined_output,
    lesson_copy,
    patch_once,
    run_process,
)


def _runner_for(language: Language) -> list[str] | None:
    if language.code == "ts":
        return typescript_command()
    return javascript_command()


def checks(directory: Path, language: Language, needs_tests: bool) -> list[CheckResult]:
    result: list[CheckResult] = []
    command = _runner_for(language)
    version = version_of([command[0], "--version"]) if command else None
    result.append(
        CheckResult(
            language.name,
            command is not None,
            version or "not found",
            "" if command else language.install_hint,
        )
    )
    if needs_tests and language.code == "ts":
        checker = typescript_checker()
        check_version = version_of([checker[0], "--version"]) if checker else None
        result.append(
            CheckResult(
                "tsc",
                checker is not None,
                check_version or "not found",
                ""
                if checker
                else (
                    "Install TypeScript with 'npm install -g typescript' "
                    "or 'bun add -g typescript'"
                ),
            )
        )
    return result


def typescript_typecheck(directory: Path) -> int:
    checker = typescript_checker()
    if checker is None:
        raise RuntimeError(
            "TypeScript lessons need tsc: install it with "
            "'npm install -g typescript' or 'bun add -g typescript'"
        )
    tsconfig = directory / "tsconfig.json"
    if tsconfig.is_file():
        command = [*checker, "--noEmit", "-p", "tsconfig.json"]
    else:
        sources = sorted(
            path.name for path in directory.glob("*.ts") if path.is_file()
        )
        if not sources:
            raise RuntimeError(f"No TypeScript files were found in {directory}")
        command = [
            *checker,
            "--noEmit",
            "--strict",
            "--target",
            "ES2020",
            "--module",
            "ESNext",
            "--moduleResolution",
            "node",
            "--skipLibCheck",
            *sources,
        ]
    result = run_process(command, cwd=directory)
    if result.returncode != 0:
        text = combined_output(result)
        if text:
            print(text, end="" if text.endswith("\n") else "\n")
        print("TypeScript type check failed.")
        return 1
    return 0


def run_output(directory: Path, language: Language) -> RunOutcome:
    runner = _runner_for(language)
    entry = source_file(directory, language, tests=False)
    if runner is None or entry is None:
        raise RuntimeError(language.install_hint)
    if language.code == "ts":
        checked = typescript_typecheck(directory)
        if checked:
            return RunOutcome(ok=False, handled=True)
    command = [*runner, str(entry)]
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
    runner = _runner_for(language)
    if runner is None:
        raise RuntimeError(language.install_hint)
    with lesson_copy(directory, lesson) as copy:
        test = source_file(copy, language, tests=True)
        if test is None:
            raise RuntimeError(f"No {language.name} test file was found in {directory}")
        unit_test = copy / ("unit_test.ts" if language.code == "ts" else "unit_test.js")
        if unit_test.is_file():
            if include_submit:
                patch_once(unit_test, r"withSubmit = false", "withSubmit = true")
            else:
                patch_once(unit_test, r"withSubmit = true", "withSubmit = false")
        if language.code == "ts":
            checked = typescript_typecheck(copy)
            if checked:
                return RunOutcome(ok=False, handled=True)
        command = [*runner, str(test)]
        result = run_process(command, cwd=copy)
        output = combined_output(result)
        return RunOutcome(
            ok=result.returncode == 0 and "✘ Fail" not in output,
            stdout=output,
            command=command,
        )
