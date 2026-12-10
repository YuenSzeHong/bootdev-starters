"""``type_cli`` lessons: bridge to the official ``bootdev`` binary."""

from __future__ import annotations

import subprocess

from ..languages import find_executable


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
