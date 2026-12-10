#!/usr/bin/env python3
"""Download Boot.dev starter files without downloading solutions."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from .api import course_overview, course_lessons, course_payload, lesson_payload
from .config import DEFAULT_COURSE
from .content import (
    print_all_free_course_notice,
    print_free_lesson_notice,
    print_local_progress_notice,
    write_lesson,
)
from .runners import (
    command_choice,
    command_interview,
    command_shell,
    command_text,
    maybe_run_lesson,
    print_task_type_notice,
)
from .state import (
    current_lesson,
    downloadable_lesson,
    requested_course,
    save_course_lesson,
)


def command_lesson(args: argparse.Namespace) -> int:
    lesson = lesson_payload(args.lesson)
    if print_free_lesson_notice(lesson):
        return 0
    print_task_type_notice(lesson, args.lesson)
    output = Path(args.output) if args.output else Path("starter-files") / lesson["slug"]
    count = write_lesson(lesson, output, args.force, args.include_readme)
    if count:
        print_local_progress_notice()
        maybe_run_lesson(lesson, args.lesson, args.run)
    return 0


def command_course(args: argparse.Namespace) -> int:
    course = course_payload(args.course)
    output = Path(args.output) if args.output else Path("starter-files") / course["slug"]
    count = 0
    for lesson, chapter_slug in course_lessons(course):
        detail = lesson_payload(lesson["uuid"])
        if print_free_lesson_notice(detail):
            continue
        print_task_type_notice(detail, lesson["uuid"])
        lesson_output = output / chapter_slug / lesson["slug"]
        count += write_lesson(
            detail, lesson_output, args.force, args.include_readme
        )
    print(f"Downloaded {count} starter file(s) from {course.get('title', course['slug'])}")
    if count:
        print_local_progress_notice()
    return 0


def command_init(args: argparse.Namespace) -> int:
    course = course_payload(args.course)
    output = Path(args.output or args.directory or ".")
    lessons = course_lessons(course)
    if print_all_free_course_notice(course, lessons):
        return 0
    for lesson, chapter_slug in lessons:
        detail = lesson_payload(lesson["uuid"])
        if detail.get("isFree") is True:
            continue
        print_task_type_notice(detail, lesson["uuid"])
        save_course_lesson(
            course, lesson, chapter_slug, output, args.force,
            True, "Initialized", args.run,
        )
        return 0
    raise RuntimeError(f"Course has no paid lessons: {args.course}")


def command_next(args: argparse.Namespace) -> int:
    course = requested_course(args.course, args.directory)
    lessons = course_lessons(course)
    try:
        index, _, _, _ = current_lesson(course, args.directory)
        start = index + 1
    except RuntimeError as error:
        if "Could not find the current lesson" not in str(error):
            raise
        start = 0
    target = downloadable_lesson(lessons, start, 1)
    if target is None:
        if start == len(lessons):
            course_name = course.get("title") or course["slug"]
            print(f'Congratulations! You completed the "{course_name}" course.')
            return 0
        raise RuntimeError("There is no next paid lesson")
    save_course_lesson(
        course, target[0], target[1], Path(args.directory), True,
        True, "Advanced", args.run,
    )
    target_index = next(index for index, item in enumerate(lessons) if item == target)
    if downloadable_lesson(lessons, target_index + 1, 1) is None:
        course_name = course.get("title") or course["slug"]
        print(f'Congratulations! You completed the "{course_name}" course.')
    return 0


def command_prev(args: argparse.Namespace) -> int:
    course = requested_course(args.course, args.directory)
    lessons = course_lessons(course)
    index, _, _, _ = current_lesson(course, args.directory)
    target = downloadable_lesson(lessons, index - 1, -1)
    if target is None:
        if index > 0:
            previous_lesson = lessons[index - 1][0]
            previous_detail = lesson_payload(previous_lesson["uuid"])
            if print_free_lesson_notice(previous_detail):
                return 0
        raise RuntimeError("There is no previous paid lesson")
    save_course_lesson(
        course, target[0], target[1], Path(args.directory), True,
        True, "Moved back in", args.run,
    )
    return 0


def command_refetch(args: argparse.Namespace) -> int:
    course = requested_course(args.course, args.directory)
    _, lesson, chapter_slug, _ = current_lesson(course, args.directory)
    save_course_lesson(
        course, lesson, chapter_slug, Path(args.directory), True,
        True, "Refetched", args.run,
    )
    return 0


def command_list(args: argparse.Namespace) -> int:
    course = course_payload(args.course)
    for lesson, chapter_slug in course_lessons(course):
        print(f"{chapter_slug}/{lesson['slug']}\t{lesson['uuid']}\t{lesson.get('title', '')}")
    return 0


def command_current(args: argparse.Namespace) -> int:
    course = requested_course(args.course, args.directory)
    try:
        _, lesson, chapter_slug, _ = current_lesson(course, args.directory)
    except RuntimeError as error:
        if "Could not find the current lesson" not in str(error):
            raise
        return 0
    print(f"{chapter_slug}/{lesson['slug']}")
    return 0


def command_courses(args: argparse.Namespace) -> int:
    query = (args.query or "").lower()
    for course in course_overview():
        searchable = " ".join(
            [course.get("uuid", ""), course.get("slug", ""), course.get("title", "")]
            + (course.get("slugAliases") or [])
        ).lower()
        if not query or query in searchable:
            print(f"{course.get('slug')}\t{course.get('uuid')}\t{course.get('title', '')}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    lesson = subparsers.add_parser("lesson", help="download one lesson's starter files")
    lesson.add_argument("lesson", help="lesson UUID or Boot.dev lesson URL")
    lesson.add_argument("-o", "--output", help="destination directory")
    lesson.add_argument("--force", action="store_true", help="overwrite existing files")
    lesson.add_argument(
        "--run",
        action="store_true",
        help="run a supported interactive lesson after downloading it without prompting",
    )
    lesson.add_argument(
        "--include-readme",
        action="store_true",
        help="write the lesson assignment and instructions to README.md",
    )
    lesson.set_defaults(function=command_lesson)

    course = subparsers.add_parser("course", help="download all starter files in a course")
    course.add_argument("course", nargs="?", default=DEFAULT_COURSE, help="course UUID or Boot.dev course URL")
    course.add_argument("-o", "--output", help="destination directory")
    course.add_argument("--force", action="store_true", help="overwrite existing files")
    course.add_argument(
        "--include-readme",
        action="store_true",
        help="write each lesson assignment and instructions to README.md",
    )
    course.set_defaults(function=command_course)

    init = subparsers.add_parser(
        "init", help="download the first paid lesson in a course"
    )
    init.add_argument(
        "course", nargs="?", default=DEFAULT_COURSE,
        help="course UUID or Boot.dev course URL",
    )
    init.add_argument(
        "directory", nargs="?", help="destination directory (default: current directory)"
    )
    init.add_argument("-o", "--output", help="destination directory")
    init.add_argument("--force", action="store_true", help="overwrite existing files")
    init.add_argument(
        "--run",
        action="store_true",
        help="run the lesson after downloading it without prompting",
    )
    init.add_argument(
        "--include-readme",
        action="store_true",
        help="write the lesson assignment and instructions to README.md",
    )
    init.set_defaults(function=command_init)

    for name, help_text in (
        ("next", "download the next paid lesson to the current directory"),
        ("prev", "download the previous paid lesson to the current directory"),
        ("refetch", "redownload the current lesson to the current directory"),
    ):
        navigation = subparsers.add_parser(name, help=help_text)
        navigation.add_argument(
            "course", nargs="?",
            help="course UUID or Boot.dev course URL",
        )
        navigation.add_argument(
            "directory", nargs="?", default=".",
            help="lesson directory (default: current directory)",
        )
        navigation.add_argument(
            "--include-readme",
            action="store_true",
            help="write the lesson assignment and instructions to README.md",
        )
        navigation.add_argument(
            "--run",
            action="store_true",
            help="run the lesson after downloading it without prompting",
        )
        navigation.set_defaults(
            function={
                "next": command_next,
                "prev": command_prev,
                "refetch": command_refetch,
            }[name]
        )

    listing = subparsers.add_parser("list", help="list lessons in a course")
    listing.add_argument("course", nargs="?", default=DEFAULT_COURSE, help="course UUID or Boot.dev course URL")
    listing.set_defaults(function=command_list)

    current = subparsers.add_parser(
        "current", help="infer the current lesson from local starter files"
    )
    current.add_argument(
        "course", nargs="?", help="course UUID or Boot.dev course URL"
    )
    current.add_argument(
        "--directory", default=".", help="folder containing the current lesson files"
    )
    current.set_defaults(function=command_current)

    choice = subparsers.add_parser("choice", help="run a multiple-choice lesson locally")
    choice.add_argument("lesson", help="lesson UUID or Boot.dev lesson URL")
    choice.set_defaults(function=command_choice)

    text = subparsers.add_parser("text", help="run a text-input lesson locally")
    text.add_argument("lesson", help="lesson UUID or Boot.dev lesson URL")
    text.set_defaults(function=command_text)

    shell = subparsers.add_parser("shell", help="run a shell lesson locally")
    shell.add_argument("lesson", help="lesson UUID or Boot.dev lesson URL")
    shell.add_argument("--directory", default=".", help="local working directory")
    shell.add_argument("--command", help="run one command instead of opening an interactive shell")
    shell.add_argument("--run-init", action="store_true", help="run lesson init commands locally")
    shell.add_argument(
        "--image",
        default="ubuntu:24.04",
        help="Container image when using Docker or Podman (default: ubuntu:24.04)",
    )
    shell.add_argument(
        "--runtime",
        choices=("auto", "native", "docker", "podman", "wsl"),
        default="auto",
        help="Linux runtime (default: auto; native Linux, Docker/Podman, or WSL)",
    )
    shell.add_argument(
        "--install-wsl",
        action="store_true",
        help="install WSL2 automatically if no Windows Linux runtime is found",
    )
    shell.set_defaults(function=command_shell)

    interview = subparsers.add_parser("interview", help="run an interview lesson locally")
    interview.add_argument("lesson", help="lesson UUID or Boot.dev lesson URL")
    interview.add_argument(
        "--llm-command",
        help="custom LLM command, for example: 'ollama run llama3.2'",
    )
    interview.add_argument(
        "--llm-provider",
        choices=("auto", "command", "openai", "anthropic", "ollama"),
        default="auto",
        help="LLM provider (default: auto; OpenAI-compatible supports --llm-base-url)",
    )
    interview.add_argument("--llm-model", help="model name for the selected provider")
    interview.add_argument("--llm-base-url", help="override the provider API base URL")
    interview.set_defaults(function=command_interview)

    courses = subparsers.add_parser("courses", help="list available Boot.dev courses")
    courses.add_argument("query", nargs="?", help="filter by course slug or title")
    courses.set_defaults(function=command_courses)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        args.function(args)
    except subprocess.CalledProcessError as error:
        command = error.cmd if isinstance(error.cmd, str) else " ".join(error.cmd)
        print(f"error: command failed ({error.returncode}): {command}", file=sys.stderr)
        return 1
    except (RuntimeError, KeyError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
