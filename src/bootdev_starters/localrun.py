"""Run code lessons locally, check toolchains, and submit their results."""

from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from .api import lesson_payload
from .auth import Session
from .config import API_ROOT
from .content import (
    lesson_data,
    lesson_files,
    print_free_lesson_notice,
    print_local_progress_notice,
    starter_files,
)
from .languages import (
    Language,
    c_command,
    find_executable,
    go_command,
    go_sources,
    javascript_command,
    language_for,
    pytest_command,
    python_available,
    python_command,
    rust_commands,
    source_file,
    typescript_checker,
    typescript_command,
    version_of,
)
from .submit import (
    build_payload,
    collect_code_files,
    describe_event,
    submission_body,
    submit_lesson,
)

SQL_API_URL = f"{API_ROOT}/courses_sql_api"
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

MUNIT_HEADER = r"""#ifndef BOOTDEV_MUNIT_H
#define BOOTDEV_MUNIT_H

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define RUN 0
#define SUBMIT 1

typedef void (*MunitTestFunc)(void);
typedef int (*MunitFlagFunc)(void);

typedef struct {
    const char *name;
    MunitTestFunc func;
    MunitFlagFunc flag;
} MunitTest;

typedef struct {
    const char *name;
    MunitTest *tests;
} MunitSuite;

static int munit_current_failed = 0;
static int munit_assertions_failed = 0;

#define munit_fail(message) \
    do { \
        printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, (message)); \
        munit_assertions_failed++; \
        munit_current_failed = 1; \
        return; \
    } while (0)

#define munit_assert_true(expr) \
    do { \
        if (!(expr)) { \
            munit_fail("expected " #expr " to be true"); \
        } \
    } while (0)

#define munit_assert_false(expr) \
    do { \
        if (expr) { \
            munit_fail("expected " #expr " to be false"); \
        } \
    } while (0)

#define munit_assert_int(actual, op, expected, ...) \
    do { \
        long long munit_a = (long long)(actual); \
        long long munit_b = (long long)(expected); \
        if (!(munit_a op munit_b)) { \
            printf("FAIL %s:%d: expected %lld %s %lld\n", \
                   __FILE__, __LINE__, munit_a, #op, munit_b); \
            munit_assertions_failed++; \
            munit_current_failed = 1; \
            return; \
        } \
    } while (0)

#define munit_assert_double_equal(actual, expected, ...) \
    do { \
        double munit_a = (double)(actual); \
        double munit_b = (double)(expected); \
        double munit_d = fabs(munit_a - munit_b); \
        double munit_scale = fmax(1.0, fabs(munit_b)); \
        if (munit_d > 1e-6 * munit_scale) { \
            printf("FAIL %s:%d: expected %.12g, got %.12g\n", \
                   __FILE__, __LINE__, munit_b, munit_a); \
            munit_assertions_failed++; \
            munit_current_failed = 1; \
            return; \
        } \
    } while (0)

#define munit_assert_string_equal(actual, expected, ...) \
    do { \
        const char *munit_a = (actual); \
        const char *munit_b = (expected); \
        if (munit_a == NULL || munit_b == NULL || strcmp(munit_a, munit_b) != 0) { \
            printf("FAIL %s:%d: expected \"%s\", got \"%s\"\n", \
                   __FILE__, __LINE__, munit_b ? munit_b : "(null)", \
                   munit_a ? munit_a : "(null)"); \
            munit_assertions_failed++; \
            munit_current_failed = 1; \
            return; \
        } \
    } while (0)

#define munit_assert_not_null(expr) \
    do { \
        if ((expr) == NULL) { \
            munit_fail("expected " #expr " not to be NULL"); \
        } \
    } while (0)

#define munit_case(flag, name, ...) \
    static int munit_flag_##name(void) { return (flag); } \
    static void name(void) __VA_ARGS__

#define munit_test(name, func) { name, func, munit_flag_##func }
#define munit_null_test { NULL, NULL, NULL }
#define munit_suite(name, tests) { name, tests }

static int munit_suite_main(
    const MunitSuite *suite,
    void *params,
    int argc,
    char *argv[]
) {
    (void)params;
    (void)argc;
    (void)argv;
    int include_submit = getenv("BOOTDEV_SUBMIT") != NULL;
    int passed = 0;
    int failed = 0;
    int skipped = 0;

    printf("Running suite: %s\n", suite->name);
    for (MunitTest *test = suite->tests; test->func != NULL; test++) {
        if (test->flag != NULL && test->flag() == SUBMIT && !include_submit) {
            skipped++;
            continue;
        }
        munit_current_failed = 0;
        test->func();
        if (munit_current_failed) {
            failed++;
        } else {
            passed++;
            printf("PASS %s\n", test->name);
        }
    }
    printf("%d passed, %d failed, %d skipped\n", passed, failed, skipped);
    return failed == 0 ? 0 : 1;
}

#endif
"""


@dataclass
class CheckResult:
    name: str
    ok: bool
    detail: str
    hint: str = ""


@dataclass
class RunOutcome:
    ok: bool
    command: list[str] = field(default_factory=list)
    output: str = ""
    detail: str = ""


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
def lesson_copy(directory: Path, lesson: dict | None = None):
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


def sql_api(code: str) -> dict:
    try:
        response = httpx.post(SQL_API_URL, json={"code": code}, timeout=60.0)
    except httpx.HTTPError as error:
        raise RuntimeError(f"Could not reach the Boot.dev SQL API: {error}") from error
    if response.status_code >= 400:
        detail = response.text.strip()[:500]
        raise RuntimeError(
            f"Boot.dev SQL API returned HTTP {response.status_code}: {detail}"
        )
    try:
        data = response.json()
    except ValueError as error:
        raise RuntimeError("The Boot.dev SQL API returned non-JSON data") from error
    if not isinstance(data, dict):
        raise RuntimeError("The Boot.dev SQL API returned an unexpected payload")
    return data


def sql_code(lesson: dict, directory: Path) -> str:
    files = collect_code_files(lesson, directory)
    statements = [
        str(file.get("content", ""))
        for file in files
        if str(file.get("name", "")).lower().endswith(".sql")
    ]
    if not statements:
        raise RuntimeError("No .sql starter files were found")
    return "\n".join(statements)


def render_sql_table(result: dict) -> None:
    headings = result.get("Headings") or []
    rows = result.get("Rows") or []
    if not isinstance(headings, list) or not isinstance(rows, list) or not headings:
        print("Statement executed; no rows were returned.")
        return
    widths = [len(str(heading)) for heading in headings]
    text_rows: list[list[str]] = []
    for row in rows:
        if not isinstance(row, list):
            continue
        values = [str(value) for value in row]
        text_rows.append(values)
        for index, value in enumerate(values[: len(widths)]):
            widths[index] = max(widths[index], len(value))
    header = " | ".join(
        str(heading).ljust(widths[index]) for index, heading in enumerate(headings)
    )
    print(header)
    print("-+-".join("-" * width for width in widths))
    for values in text_rows:
        print(
            " | ".join(
                value.ljust(widths[index])
                for index, value in enumerate(values[: len(widths)])
            )
        )
    print(f"({len(text_rows)} row{'s' if len(text_rows) != 1 else ''})")


def sql_command(args: object, lesson: dict) -> int:
    directory = Path(getattr(args, "directory", ".")).expanduser().resolve()
    code = sql_code(lesson, directory)
    result = sql_api(code)
    render_sql_table(result)
    if not getattr(args, "submit", False):
        print_local_progress_notice()
        return 0
    return submit_lesson_result(args, lesson, sql_result=result)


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

        if language.code == "py":
            available, detail = python_available(directory)
            checks.append(
                CheckResult(
                    "Python",
                    available,
                    detail,
                    "" if available else language.install_hint,
                )
            )
            if needs_tests:
                command = pytest_command(directory)
                checks.append(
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
        elif language.code == "go":
            binary = go_command()
            version = version_of([binary, "version"]) if binary else None
            checks.append(
                CheckResult(
                    "Go",
                    binary is not None,
                    version or "not found",
                    "" if binary else language.install_hint,
                )
            )
        elif language.code in {"ts", "js"}:
            command = (
                typescript_command()
                if language.code == "ts"
                else javascript_command()
            )
            version = version_of([command[0], "--version"]) if command else None
            checks.append(
                CheckResult(
                    language.name,
                    command is not None,
                    version or "not found",
                    "" if command else language.install_hint,
                )
            )
            if needs_tests:
                checker = typescript_checker()
                check_version = (
                    version_of([checker[0], "--version"]) if checker else None
                )
                checks.append(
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
        elif language.code == "c":
            compiler = c_command()
            version = version_of([compiler, "--version"]) if compiler else None
            checks.append(
                CheckResult(
                    "C compiler",
                    compiler is not None,
                    version or "not found",
                    "" if compiler else language.install_hint,
                )
            )
        elif language.code == "rs":
            cargo, rustc = rust_commands()
            binary = cargo or rustc
            version = version_of([binary, "--version"]) if binary else None
            checks.append(
                CheckResult(
                    "Rust",
                    binary is not None,
                    version or "not found",
                    "" if binary else language.install_hint,
                )
            )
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


def run_code_output(args: object, lesson: dict) -> int:
    language = language_of(lesson)
    directory = Path(getattr(args, "directory", ".")).expanduser().resolve()
    entry = source_file(directory, language, tests=False)
    if entry is None and language.code not in {"go", "rs"}:
        raise RuntimeError(f"No {language.name} entry file was found in {directory}")

    temporary_binary: str | None = None
    if language.code == "py":
        assert entry is not None
        command = [*python_command(directory), str(entry)]
    elif language.code == "go":
        binary = go_command()
        if binary is None:
            raise RuntimeError(language.install_hint)
        sources = go_sources(directory)
        if not sources:
            raise RuntimeError(f"No Go source files were found in {directory}")
        command = [binary, "run", *(str(path) for path in sources)]
    elif language.code == "ts":
        runner = typescript_command()
        if runner is None or entry is None:
            raise RuntimeError(language.install_hint)
        checked = typescript_typecheck(directory)
        if checked:
            print_local_progress_notice()
            return checked
        command = [*runner, str(entry)]
    elif language.code == "js":
        runner = javascript_command()
        if runner is None or entry is None:
            raise RuntimeError(language.install_hint)
        command = [*runner, str(entry)]
    elif language.code == "c":
        compiler = c_command()
        if compiler is None:
            raise RuntimeError(language.install_hint)
        sources = sorted(path.name for path in directory.glob("*.c") if path.is_file())
        if not sources:
            raise RuntimeError(f"No C source files were found in {directory}")
        temporary_binary = str(Path(tempfile.mkdtemp(prefix="bootdev-c-")) / "lesson")
        command = [compiler, "-std=c11", "-O0", *sources, "-lm", "-o", temporary_binary]
    elif language.code == "rs":
        cargo, rustc = rust_commands()
        if (directory / "Cargo.toml").is_file() and cargo:
            command = [cargo, "run", "--quiet"]
        elif rustc and entry is not None:
            temporary_binary = str(Path(tempfile.mkdtemp(prefix="bootdev-rs-")) / "lesson")
            command = [rustc, str(entry), "-o", temporary_binary]
        else:
            raise RuntimeError(language.install_hint)
    else:
        raise RuntimeError(f"Running {language.name} lessons is not supported yet")

    try:
        result = run_process(command, cwd=directory)
        if temporary_binary and language.code == "c" and result.returncode == 0:
            result = run_process([temporary_binary], cwd=directory)
    finally:
        if temporary_binary:
            Path(temporary_binary).unlink(missing_ok=True)

    output = result.stdout or ""
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr)
    if output:
        print(output, end="")

    expected = code_data(lesson).get("codeExpectedOutput")
    ok = result.returncode == 0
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
            input_text="",
            directory=directory,
        )
    print_local_progress_notice()
    return 0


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


def run_tests(args: object, lesson: dict) -> int:
    language = language_of(lesson)
    directory = Path(getattr(args, "directory", ".")).expanduser().resolve()
    include_submit = bool(getattr(args, "all", False) or getattr(args, "submit", False))

    if language.code == "py":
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
            ok = result.returncode == 0
            output = combined_output(result)
    elif language.code == "go":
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
            result = run_process([binary, "test", "."], cwd=copy)
            ok = result.returncode == 0
            output = combined_output(result)
    elif language.code in {"ts", "js"}:
        runner = (
            typescript_command() if language.code == "ts" else javascript_command()
        )
        if runner is None:
            raise RuntimeError(language.install_hint)
        with lesson_copy(directory, lesson) as copy:
            test = source_file(copy, language, tests=True)
            if test is None:
                raise RuntimeError(f"No {language.name} test file was found in {directory}")
            if include_submit:
                unit_test = copy / ("unit_test.ts" if language.code == "ts" else "unit_test.js")
                if unit_test.is_file():
                    patch_once(unit_test, r"withSubmit = false", "withSubmit = true")
            if language.code == "ts":
                checked = typescript_typecheck(copy)
                if checked:
                    print_local_progress_notice()
                    return checked
            result = run_process([*runner, str(test)], cwd=copy)
            output = combined_output(result)
            ok = result.returncode == 0 and "✘ Fail" not in output
    elif language.code == "c":
        compiler = c_command()
        if compiler is None:
            raise RuntimeError(language.install_hint)
        with lesson_copy(directory, lesson) as copy:
            (copy / "munit.h").write_text(MUNIT_HEADER, encoding="utf-8")
            sources = sorted(path.name for path in copy.glob("*.c") if path.is_file())
            if not sources:
                raise RuntimeError(f"No C source files were found in {directory}")
            binary = Path(tempfile.mkdtemp(prefix="bootdev-c-")) / "tests"
            compile_result = run_process(
                [compiler, "-std=c11", "-O0", *sources, "-lm", "-o", str(binary)],
                cwd=copy,
            )
            if compile_result.returncode != 0:
                print(combined_output(compile_result), end="")
                print_local_progress_notice()
                return 1
            env = os.environ.copy()
            if include_submit:
                env["BOOTDEV_SUBMIT"] = "1"
            result = run_process([str(binary)], cwd=copy, env=env)
            ok = result.returncode == 0
            output = combined_output(result)
            shutil.rmtree(binary.parent, ignore_errors=True)
    elif language.code == "rs":
        cargo, rustc = rust_commands()
        if (directory / "Cargo.toml").is_file() and cargo:
            command = [cargo, "test", "--quiet"]
            result = run_process(command, cwd=directory)
        elif rustc:
            test = source_file(directory, language, tests=True)
            if test is None:
                raise RuntimeError(f"No Rust test file was found in {directory}")
            binary = Path(tempfile.mkdtemp(prefix="bootdev-rust-")) / "tests"
            compile_result = run_process(
                [rustc, "--test", str(test), "-o", str(binary)],
                cwd=directory,
            )
            if compile_result.returncode != 0:
                print(combined_output(compile_result), end="")
                print_local_progress_notice()
                return 1
            result = run_process([str(binary)], cwd=directory)
            shutil.rmtree(binary.parent, ignore_errors=True)
        else:
            raise RuntimeError(language.install_hint)
        ok = result.returncode == 0
        output = combined_output(result)
    else:
        raise RuntimeError(f"Running {language.name} tests is not supported yet")

    if output:
        print(output, end="" if output.endswith("\n") else "\n")
    if ok:
        print("Tests passed.")
    else:
        print("Tests failed.")
    if not ok:
        print_local_progress_notice()
        return 1
    if getattr(args, "submit", False):
        return submit_lesson_result(
            args,
            lesson,
            input_text="",
            directory=directory,
        )
    print_local_progress_notice()
    return 0


def repository_url(args: object, lesson: dict) -> str:
    """Return the repository URL from a flag, a prompt, or piped stdin."""
    repo = getattr(args, "repo", None) or getattr(args, "input", None)
    if not isinstance(repo, str) or not repo.strip():
        if sys.stdin.isatty():
            data = lesson_data(lesson, "lessonDataGitHubChecks")
            checks = data.get("gitHubChecks", {}).get("steps") or []
            if checks:
                print("This lesson checks a public Git repository:")
                for step in checks:
                    if isinstance(step, dict):
                        label = step.get("description") or step.get("stepType") or ""
                        if label:
                            print(f"  - {label}")
            try:
                repo = input("Git repository URL: ")
            except EOFError as error:
                raise RuntimeError("No repository URL was provided") from error
        else:
            repo = sys.stdin.read()
    repo = repo.strip() if isinstance(repo, str) else ""
    if not repo:
        raise RuntimeError(
            "Pass --repo <public git URL>, or pipe the URL on stdin"
        )
    if not re.match(r"^https?://", repo):
        raise RuntimeError("The repository URL must start with http:// or https://")
    return repo


def run_github(args: object, lesson: dict) -> int:
    data = lesson_data(lesson, "lessonDataGitHubChecks")
    checks = data.get("gitHubChecks", {}).get("steps") or []
    for step in checks:
        if isinstance(step, dict):
            print(f"- {step.get('stepType')}: {step.get('description', '')}".rstrip(": "))

    repo = repository_url(args, lesson)
    print(f"Repository: {repo}")
    if getattr(args, "submit", False):
        return submit_lesson_result(args, lesson, input_text=str(repo))
    print("Run the checks on Boot.dev, or pass --submit to send this URL.")
    return 0


def run_cli(args: object, lesson: dict) -> int:
    binary = find_executable("bootdev")
    if binary is None:
        raise RuntimeError(
            "type_cli lessons need the official Boot.dev CLI: install "
            "'bootdev' from https://github.com/bootdotdev/bootdev"
        )
    lesson_uuid = lesson.get("uuid")
    if not lesson_uuid:
        raise RuntimeError("Lesson is missing a UUID")
    subprocess.run([binary, "run", str(lesson_uuid)], check=True)
    if getattr(args, "submit", False):
        subprocess.run([binary, "submit", str(lesson_uuid)], check=True)
    return 0


def detect_shell_runtime(requested: str) -> str | None:
    if requested != "auto":
        if requested == "native" and not sys.platform.startswith("linux"):
            return None
        if requested in {"docker", "podman"}:
            return requested if shutil.which(requested) else None
        if requested == "wsl":
            return "wsl" if shutil.which("wsl.exe") else None
        return requested
    if sys.platform.startswith("linux"):
        return "native"
    if shutil.which("docker"):
        return "docker"
    if shutil.which("podman"):
        return "podman"
    if os.name == "nt" and shutil.which("wsl.exe"):
        return "wsl"
    return None


def capture_shell_commands(
    directory: Path,
    commands: list[str],
    image: str,
    runtime: str,
) -> list[dict]:
    resolved = detect_shell_runtime(runtime)
    if resolved is None:
        raise RuntimeError(
            "No Linux runtime found; install Docker or Podman, or use Linux/WSL2"
        )
    results_dir = directory / f".bootdev-shell-{os.getpid()}"
    if results_dir.exists():
        shutil.rmtree(results_dir)
    results_dir.mkdir()
    try:
        for index, command in enumerate(commands, 1):
            (results_dir / f"{index}.cmd").write_text(command, encoding="utf-8")
        name = results_dir.name
        lines = ["set +e"]
        for index in range(1, len(commands) + 1):
            lines.append(
                f'{{ eval "$(cat {name}/{index}.cmd)"; }} '
                f"> {name}/{index}.out 2> {name}/{index}.err"
            )
            lines.append(f"echo $? > {name}/{index}.code")
        script = "\n".join(lines)

        if resolved == "native":
            run_process(["bash", "-c", script], cwd=directory)
        elif resolved in {"docker", "podman"}:
            argv = [
                resolved,
                "run",
                "--rm",
                "--mount",
                f"type=bind,src={directory},dst=/home/user",
                "--workdir",
                "/home/user",
                image,
                "bash",
                "-lc",
                script,
            ]
            result = run_process(argv, cwd=directory)
            if result.returncode != 0 and not (results_dir / "1.code").is_file():
                detail = combined_output(result).strip()
                message = f"{resolved} could not run {image}"
                if detail:
                    message = f"{message}: {detail}"
                raise RuntimeError(message)
        elif resolved == "wsl":
            wsl_directory = subprocess.run(
                ["wsl.exe", "wslpath", "-a", str(directory)],
                capture_output=True,
                text=True,
                check=True,
            ).stdout.strip()
            run_process(
                ["wsl.exe", "--cd", wsl_directory, "--", "bash", "-lc", script],
                cwd=directory,
            )
        else:
            raise RuntimeError(f"Unsupported Linux runtime: {resolved}")

        results: list[dict] = []
        for index, command in enumerate(commands, 1):
            code_file = results_dir / f"{index}.code"
            out_file = results_dir / f"{index}.out"
            err_file = results_dir / f"{index}.err"
            exit_code = 1
            if code_file.is_file():
                try:
                    exit_code = int(code_file.read_text(encoding="utf-8").strip() or "1")
                except ValueError:
                    exit_code = 1
            results.append(
                {
                    "command": command,
                    "commandExists": exit_code != 127,
                    "exitCode": exit_code,
                    "stdout": out_file.read_text(encoding="utf-8", errors="replace")
                    if out_file.is_file()
                    else "",
                    "stderr": err_file.read_text(encoding="utf-8", errors="replace")
                    if err_file.is_file()
                    else "",
                }
            )
        return results
    finally:
        shutil.rmtree(results_dir, ignore_errors=True)


def command_matches(command: str, match: dict) -> bool:
    for value in match.get("lastContains") or []:
        if str(value) not in command:
            return False
    for value in match.get("commandContainsAll") or []:
        if str(value) not in command:
            return False
    for value in match.get("commandContainsNone") or []:
        if str(value) in command:
            return False
    last_is = match.get("lastIs")
    if isinstance(last_is, str) and command != last_is:
        return False
    return True


def match_shell_checks(
    checks: list[dict], commands: list[str], results: list[dict]
) -> list[dict]:
    selected: list[dict] = []
    for index, check in enumerate(checks, 1):
        match = check.get("matchCommand")
        if not isinstance(match, dict):
            match = {}
        chosen = None
        for command_index in range(len(commands) - 1, -1, -1):
            if command_matches(commands[command_index], match):
                chosen = results[command_index]
                break
        if chosen is None:
            required = match.get("lastContains") or match.get("commandContainsAll") or []
            raise RuntimeError(
                f"Check {index} needs a command containing: "
                f"{', '.join(str(value) for value in required)}; "
                "pass it with --command"
            )
        selected.append(chosen)
    return selected


def submit_shell_lesson(args: object, lesson: dict) -> int:
    commands = list(getattr(args, "command", None) or [])
    if not commands:
        raise RuntimeError(
            "shell --submit needs at least one --command; commands run in one "
            "shell session and are matched to the lesson checks"
        )
    directory = Path(getattr(args, "directory", ".")).expanduser().resolve()
    session = Session.open(getattr(args, "config", None), require=True)
    if session is None:
        raise RuntimeError("A Boot.dev login is required to submit.")
    with session:
        response = session.request(
            "GET", f"/v1/lessons/{lesson.get('uuid')}/shell-checks"
        )
    if not isinstance(response, dict):
        raise RuntimeError("Unexpected shell checks response from Boot.dev")
    checks = response.get("checks") or []
    if not isinstance(checks, list) or not checks:
        raise RuntimeError("This lesson has no shell checks to submit")
    results = capture_shell_commands(
        directory,
        commands,
        str(getattr(args, "image", "ubuntu:24.04")),
        str(getattr(args, "runtime", "auto")),
    )
    selected = match_shell_checks(checks, commands, results)
    return submit_lesson_result(args, lesson, shell_results=selected)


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


def command_doctor(args: argparse.Namespace) -> int:
    return doctor_lesson(args)


def command_run(args: argparse.Namespace) -> int:
    return run_code_lesson(args)
