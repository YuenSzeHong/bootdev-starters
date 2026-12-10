"""Shell lesson submission: capture commands and match them to checks."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from ..auth import Session
from .common import combined_output, run_process, submit_lesson_result


def detect_shell_runtime(requested: str) -> str | None:
    """Resolve ``auto`` with one shared order: native Linux first, then
    containers, then WSL. Interactive and submission paths must agree."""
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
