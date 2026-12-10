"""Language toolchains used to run Boot.dev code lessons locally."""

from __future__ import annotations

import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Language:
    code: str
    name: str
    entry_files: tuple[str, ...]
    test_files: tuple[str, ...]
    install_hint: str


LANGUAGES: dict[str, Language] = {
    "py": Language(
        code="py",
        name="Python",
        entry_files=("main.py",),
        test_files=("main_test.py", "test_main.py"),
        install_hint="Install Python 3 from https://www.python.org/downloads/",
    ),
    "go": Language(
        code="go",
        name="Go",
        entry_files=("main.go",),
        test_files=("main_test.go",),
        install_hint="Install Go from https://go.dev/dl/",
    ),
    "ts": Language(
        code="ts",
        name="TypeScript",
        entry_files=("main.ts",),
        test_files=("main_test.ts",),
        install_hint=(
            "Install Bun from https://bun.sh/ or install tsx with "
            "'npm install -g tsx'"
        ),
    ),
    "js": Language(
        code="js",
        name="JavaScript",
        entry_files=("main.js",),
        test_files=("main_test.js",),
        install_hint=(
            "Install Bun from https://bun.sh/ or Node.js from "
            "https://nodejs.org/"
        ),
    ),
    "c": Language(
        code="c",
        name="C",
        entry_files=("main.c",),
        test_files=("main.c",),
        install_hint=(
            "Install clang (recommended by Boot.dev) or gcc: "
            "clang on Debian/Ubuntu or macOS, MSYS2 on Windows"
        ),
    ),
    "rs": Language(
        code="rs",
        name="Rust",
        entry_files=("main.rs",),
        test_files=("main.rs",),
        install_hint="Install Rust with https://rustup.rs/",
    ),
    "sql": Language(
        code="sql",
        name="SQL",
        entry_files=(),
        test_files=(),
        install_hint="SQL lessons run against the Boot.dev SQL API; no local tool is needed.",
    ),
}


def language_for(prog_lang: object) -> Language | None:
    if not isinstance(prog_lang, str):
        return None
    return LANGUAGES.get(prog_lang)


def find_executable(*names: str) -> str | None:
    for name in names:
        path = shutil.which(name)
        if path:
            return path
    return None


def version_of(command: list[str]) -> str | None:
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    text = (result.stdout or result.stderr).strip().splitlines()
    return text[0] if text else None


def python_command(start: Path) -> list[str]:
    """Prefer a virtualenv next to the lesson, then the running interpreter."""
    for base in (start, *list(start.parents)[:3]):
        for name in (".venv", "venv"):
            bin_dir = "Scripts" if sys.platform == "win32" else "bin"
            candidate = base / name / bin_dir / "python"
            if candidate.is_file():
                return [str(candidate)]
    return [sys.executable]


def python_available(start: Path) -> tuple[bool, str]:
    command = python_command(start)
    version = version_of([*command, "--version"])
    return version is not None, version or "not found"


def pytest_command(start: Path) -> list[str] | None:
    python = python_command(start)
    try:
        result = subprocess.run(
            [*python, "-m", "pytest", "--version"],
            capture_output=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        result = None
    if result is not None and result.returncode == 0:
        return [*python, "-m", "pytest"]
    executable = find_executable("pytest")
    if executable:
        return [executable]
    uv = find_executable("uv")
    if uv:
        return [uv, "run", "--no-project", "--with", "pytest", "python", "-m", "pytest"]
    return None


def go_command() -> str | None:
    return find_executable("go")


def typescript_command() -> list[str] | None:
    bun = find_executable("bun")
    if bun:
        return [bun, "run"]
    tsx = find_executable("tsx")
    if tsx:
        return [tsx]
    return None


def typescript_checker() -> list[str] | None:
    tsc = find_executable("tsc")
    if tsc:
        return [tsc]
    npx = find_executable("npx")
    if npx:
        return [npx, "--yes", "--package", "typescript", "tsc"]
    return None


def javascript_command() -> list[str] | None:
    bun = find_executable("bun")
    if bun:
        return [bun, "run"]
    node = find_executable("node")
    if node:
        return [node]
    return None


def c_command() -> str | None:
    return find_executable("clang", "cc", "gcc")


def rust_commands() -> tuple[str | None, str | None]:
    return find_executable("cargo"), find_executable("rustc")


def first_existing(directory: Path, names: tuple[str, ...]) -> Path | None:
    for name in names:
        candidate = directory / name
        if candidate.is_file():
            return candidate
    return None


def go_sources(directory: Path) -> list[Path]:
    """Return the non-test Go files that make up the lesson package."""
    return sorted(
        path
        for path in directory.glob("*.go")
        if path.is_file() and not path.name.endswith("_test.go")
    )


def source_file(
    directory: Path, language: Language, *, tests: bool
) -> Path | None:
    preferred = first_existing(
        directory, language.test_files if tests else language.entry_files
    )
    if preferred is not None:
        return preferred
    suffixes = {
        "py": ".py",
        "go": ".go",
        "ts": ".ts",
        "js": ".js",
        "c": ".c",
        "rs": ".rs",
    }.get(language.code)
    if suffixes is None:
        return None
    for candidate in sorted(directory.glob(f"*{suffixes}")):
        name = candidate.name
        if candidate.is_dir():
            continue
        if tests:
            if name.endswith("_test" + suffixes) or name.startswith("test_"):
                return candidate
        elif "_test" not in name and not name.endswith(".d.ts"):
            return candidate
    return None
