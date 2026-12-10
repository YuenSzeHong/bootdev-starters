"""Local runner for Rust lessons."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from ..languages import Language, rust_commands, source_file, version_of
from .common import CheckResult, RunOutcome, combined_output, run_process


def checks(directory: Path, language: Language, needs_tests: bool) -> list[CheckResult]:
    cargo, rustc = rust_commands()
    binary = cargo or rustc
    version = version_of([binary, "--version"]) if binary else None
    return [
        CheckResult(
            "Rust",
            binary is not None,
            version or "not found",
            "" if binary else language.install_hint,
        )
    ]


def run_output(directory: Path, language: Language) -> RunOutcome:
    cargo, rustc = rust_commands()
    if (directory / "Cargo.toml").is_file() and cargo:
        command = [cargo, "run", "--quiet"]
        result = run_process(command, cwd=directory)
        return RunOutcome(
            ok=result.returncode == 0,
            stdout=result.stdout or "",
            stderr=result.stderr or "",
            command=command,
        )
    entry = source_file(directory, language, tests=False)
    if rustc and entry is not None:
        binary_dir = Path(tempfile.mkdtemp(prefix="bootdev-rs-"))
        binary = binary_dir / "lesson"
        try:
            command = [rustc, str(entry), "-o", str(binary)]
            compile_result = run_process(command, cwd=directory)
            if compile_result.returncode != 0:
                return RunOutcome(
                    ok=False, stderr=combined_output(compile_result), command=command
                )
            result = run_process([str(binary)], cwd=directory)
            return RunOutcome(
                ok=result.returncode == 0,
                stdout=result.stdout or "",
                stderr=result.stderr or "",
                command=command,
            )
        finally:
            shutil.rmtree(binary_dir, ignore_errors=True)
    raise RuntimeError(language.install_hint)


def run_tests(
    directory: Path, language: Language, lesson: dict, include_submit: bool
) -> RunOutcome:
    del lesson, include_submit  # Rust lessons have no run/submit split yet.
    cargo, rustc = rust_commands()
    if (directory / "Cargo.toml").is_file() and cargo:
        command = [cargo, "test", "--quiet"]
        result = run_process(command, cwd=directory)
        return RunOutcome(
            ok=result.returncode == 0, stdout=combined_output(result), command=command
        )
    if rustc:
        test = source_file(directory, language, tests=True)
        if test is None:
            raise RuntimeError(f"No Rust test file was found in {directory}")
        binary_dir = Path(tempfile.mkdtemp(prefix="bootdev-rust-"))
        binary = binary_dir / "tests"
        try:
            command = [rustc, "--test", str(test), "-o", str(binary)]
            compile_result = run_process(command, cwd=directory)
            if compile_result.returncode != 0:
                return RunOutcome(
                    ok=False, stdout=combined_output(compile_result), command=command
                )
            result = run_process([str(binary)], cwd=directory)
            return RunOutcome(
                ok=result.returncode == 0,
                stdout=combined_output(result),
                command=command,
            )
        finally:
            shutil.rmtree(binary_dir, ignore_errors=True)
    raise RuntimeError(language.install_hint)
