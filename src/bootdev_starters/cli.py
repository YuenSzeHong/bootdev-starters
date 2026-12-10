#!/usr/bin/env python3
"""Download Boot.dev starter files without downloading solutions."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

from .api import course_lessons, course_overview, course_payload, lesson_payload
from .auth import AuthConfig, Session, login_with_code, logout
from .config import DEFAULT_COURSE
from .content import (
    lesson_data,
    print_free_course_notice,
    print_free_lesson_notice,
    print_local_progress_notice,
    write_lesson,
)
from .localrun import (
    command_doctor,
    command_run,
    repository_url,
    sql_api,
    sql_code,
)
from .private import (
    course_progress_by_lesson,
    current_user,
    dashboard_content,
    lesson_completion_feed,
    summarize_progress,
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
    adjacent_lesson,
    current_lesson,
    requested_course,
    save_course_lesson,
)
from .submit import (
    PayloadError,
    build_payload,
    choice_questions,
    describe_event,
    submission_body,
    submit_lesson,
)


def command_lesson(args: argparse.Namespace) -> int:
    lesson = lesson_payload(args.lesson)
    print_free_lesson_notice(lesson)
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
    print_free_course_notice(course, lessons)
    for lesson, chapter_slug in lessons:
        save_course_lesson(
            course, lesson, chapter_slug, output, args.force,
            True, "Initialized", args.run,
        )
        return 0
    raise RuntimeError(f"Course has no lessons: {args.course}")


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
    target = adjacent_lesson(lessons, start)
    if target is None:
        if start == len(lessons):
            course_name = course.get("title") or course["slug"]
            print(f'Congratulations! You completed the "{course_name}" course.')
            return 0
        raise RuntimeError("There is no next lesson")
    save_course_lesson(
        course, target[0], target[1], Path(args.directory), True,
        True, "Advanced", args.run,
    )
    target_index = next(index for index, item in enumerate(lessons) if item == target)
    if adjacent_lesson(lessons, target_index + 1) is None:
        course_name = course.get("title") or course["slug"]
        print(f'Congratulations! You completed the "{course_name}" course.')
    return 0


def command_prev(args: argparse.Namespace) -> int:
    course = requested_course(args.course, args.directory)
    lessons = course_lessons(course)
    index, _, _, _ = current_lesson(course, args.directory)
    target = adjacent_lesson(lessons, index - 1)
    if target is None:
        raise RuntimeError("There is no previous lesson")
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


def command_login(args: argparse.Namespace) -> int:
    config = AuthConfig.load(args.config)
    code = args.code
    if not code:
        print(f"Open this page in your browser:\n  {config.frontend_url}/cli/login")
        try:
            code = input("Paste your login code: ")
        except EOFError as error:
            raise RuntimeError("No login code was provided") from error
    config = login_with_code(code, args.config)
    handle = None
    try:
        with Session(config) as session:
            handle = current_user(session).get("handle")
    except RuntimeError:
        pass
    print(f"Logged in as @{handle}." if handle else "Logged in successfully.")
    print(f"Credentials saved to {config.path}")
    return 0


def command_logout(args: argparse.Namespace) -> int:
    config = AuthConfig.load(args.config)
    if not config.refresh_token:
        print("Not logged in.")
        return 0
    logout(config)
    print("Logged out successfully.")
    return 0


def command_status(args: argparse.Namespace) -> int:
    config = AuthConfig.load(args.config)
    status: dict = {
        "mode": "anonymous",
        "config": str(config.path),
        "loggedIn": False,
        "handle": None,
    }
    if args.anonymous:
        status["reason"] = "--anonymous"
    elif config.refresh_token:
        with Session(config) as session:
            if session.ensure_fresh():
                try:
                    user = current_user(session)
                except RuntimeError:
                    status["expired"] = True
                else:
                    status.update(
                        mode="authenticated",
                        loggedIn=True,
                        handle=user.get("handle"),
                    )
            else:
                status["expired"] = True

    if args.json:
        print(json.dumps(status, indent=2, ensure_ascii=False))
        return 0

    print(f"Mode: {status['mode']}")
    print(f"Config: {status['config']}")
    if status.get("handle"):
        print(f"Logged in as @{status['handle']}")
    elif status["mode"] == "anonymous":
        if args.anonymous:
            print("Using --anonymous; saved credentials are ignored.")
        else:
            print("Not logged in. Run 'bootdev-starters login' to authenticate.")
    else:
        print("Authentication expired. Run 'bootdev-starters login' again.")
    return 0


def command_progress(args: argparse.Namespace) -> int:
    session = Session.open(args.config, anonymous=args.anonymous, require=True)
    if session is None:
        raise RuntimeError("A Boot.dev login is required for progress.")
    with session:
        if args.feed:
            events = lesson_completion_feed(session)[: args.limit]
            if args.json:
                print(json.dumps(events, indent=2, ensure_ascii=False))
                return 0
            if not events:
                print("No completed lessons yet.")
                return 0
            for event in events:
                user = event.get("user")
                handle = user.get("handle") if isinstance(user, dict) else None
                who = f"@{handle}" if handle else "You"
                print(
                    f"{who}\t{event.get('courseName', '')}\t"
                    f"{event.get('uuid', '')}"
                )
            return 0

        if args.course:
            course = course_payload(args.course)
            lessons = course_lessons(course)
            if not lessons:
                raise RuntimeError(f"Course has no lessons: {args.course}")
            progress = course_progress_by_lesson(session, lessons[0][0]["uuid"])
        else:
            dashboard = dashboard_content(session)
            course = dashboard.get("currentCourse") or {}
            progress = dashboard.get("currentCourseProgress") or {}

    if args.json:
        print(json.dumps(progress, indent=2, ensure_ascii=False))
        return 0

    summary = summarize_progress(progress)
    title = course.get("title") or course.get("slug") or "Current course"
    print(title)
    print(
        f"{summary['complete']}/{summary['total']} required lessons complete "
        f"({summary['percent']:.1f}%)"
    )
    next_lesson = summary.get("next")
    if next_lesson:
        if next_lesson["chapterTitle"] == next_lesson["title"]:
            print(f"Next: {next_lesson['title']}")
        else:
            print(
                f"Next: {next_lesson['chapterTitle']} / "
                f"{next_lesson['title']}"
            )
    else:
        print("Next: course complete")
    for chapter in summary["chapters"]:
        print(f"  {chapter['title']}: {chapter['complete']}/{chapter['total']}")
    return 0


def read_answer(args: argparse.Namespace, lesson: dict) -> str:
    if args.input is not None:
        return args.input
    if args.input_file:
        return Path(args.input_file).read_text(encoding="utf-8").rstrip("\n")
    if not sys.stdin.isatty():
        return sys.stdin.read().rstrip("\n")
    if lesson.get("type") == "type_text_input":
        print(lesson_data(lesson, "lessonDataTextInput").get("readme", ""))
    elif lesson.get("type") == "type_interview_chat":
        print(lesson_data(lesson, "lessonDataInterviewChat").get("studentPrompt", ""))
    return input("Answer: ")


def read_choice_answers(args: argparse.Namespace, lesson: dict) -> list[str]:
    values = list(args.answer or [])
    if values:
        return values
    if not sys.stdin.isatty():
        raise PayloadError(
            "Pass one --answer for each multiple-choice question"
        )
    for number, question in enumerate(choice_questions(lesson), 1):
        print(f"\n{number}. {question.get('question', '')}")
        for option_number, answer in enumerate(question.get("answers") or [], 1):
            print(f"  {option_number}. {answer}")
        values.append(input("Answer: "))
    return values


def submit_cli_lesson(args: argparse.Namespace, lesson: dict) -> int:
    lesson_uuid = lesson.get("uuid")
    if not lesson_uuid:
        raise RuntimeError("Lesson is missing a UUID")
    command = ["bootdev", "submit", lesson_uuid]
    if args.dry_run:
        print(
            json.dumps(
                {
                    "type": "type_cli",
                    "lessonUUID": lesson_uuid,
                    "command": command,
                },
                indent=2,
            )
        )
        return 0
    if args.anonymous:
        raise RuntimeError("Submissions require a login; remove --anonymous.")
    if args.no_submit:
        raise RuntimeError("Submitting is disabled by --no-submit.")
    binary = shutil.which("bootdev")
    if not binary:
        raise RuntimeError(
            "type_cli lessons need the official Boot.dev CLI: install "
            "'bootdev' from https://github.com/bootdotdev/bootdev"
        )
    subprocess.run([binary, *command[1:]], check=True)
    return 0


def command_submit(args: argparse.Namespace) -> int:
    if args.lesson:
        lesson = lesson_payload(args.lesson)
    else:
        course = requested_course(None, args.directory)
        _, item, _, _ = current_lesson(course, args.directory)
        lesson = lesson_payload(item["uuid"])

    print_free_lesson_notice(lesson)
    if lesson.get("type") == "type_cli":
        return submit_cli_lesson(args, lesson)

    lesson_type = lesson.get("type")
    if lesson_type == "type_shell":
        from .localrun import submit_shell_lesson

        return submit_shell_lesson(args, lesson)
    if lesson_type == "type_github_checks":
        payload = build_payload(lesson, input_text=repository_url(args, lesson))
    elif lesson_type == "type_code_sql":
        payload = build_payload(
            lesson,
            directory=Path(args.directory),
            sql_result=sql_api(sql_code(lesson, Path(args.directory))),
        )
    elif lesson_type == "type_choice":
        payload = build_payload(
            lesson, answers=read_choice_answers(args, lesson)
        )
    elif lesson_type in {"type_text_input", "type_interview_chat"}:
        payload = build_payload(lesson, input_text=read_answer(args, lesson))
    elif lesson_type in {"type_code", "type_code_tests"}:
        input_text = args.input
        if input_text is None and args.input_file:
            input_text = (
                Path(args.input_file)
                .read_text(encoding="utf-8")
                .rstrip("\n")
            )
        payload = build_payload(
            lesson,
            input_text=input_text,
            directory=Path(args.directory),
        )
    else:
        payload = build_payload(lesson)

    body = submission_body(lesson, payload)
    if args.dry_run:
        print(json.dumps(body, indent=2, ensure_ascii=False))
        return 0
    if args.anonymous:
        raise RuntimeError("Submissions require a login; remove --anonymous.")
    if args.no_submit:
        raise RuntimeError("Submitting is disabled by --no-submit.")

    session = Session.open(args.config, require=True)
    if session is None:
        raise RuntimeError("A Boot.dev login is required to submit.")
    with session:
        event = submit_lesson(session, lesson, body)
    print(describe_event(event))
    if event.get("resultSlug") in {"failure", "system-error"}:
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config",
        help="config file (default: $BOOTDEV_CONFIG, then the official CLI paths)",
    )
    parser.add_argument(
        "--anonymous",
        action="store_true",
        help="ignore saved credentials and make no authenticated requests",
    )
    parser.add_argument(
        "--no-submit",
        action="store_true",
        help="never submit lesson progress to Boot.dev",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    login = subparsers.add_parser("login", help="authenticate with a login code")
    login.add_argument(
        "code", nargs="?", help="login code from https://boot.dev/cli/login"
    )
    login.set_defaults(function=command_login)

    logout_parser = subparsers.add_parser(
        "logout", help="clear saved credentials"
    )
    logout_parser.set_defaults(function=command_logout)

    status = subparsers.add_parser(
        "status", help="show the current login and config status"
    )
    status.add_argument("--json", action="store_true", help="print JSON")
    status.set_defaults(function=command_status)

    progress = subparsers.add_parser(
        "progress", help="show Boot.dev course progress"
    )
    progress.add_argument(
        "course", nargs="?", help="course UUID or Boot.dev course URL"
    )
    progress.add_argument(
        "--json", action="store_true", help="print the raw progress payload"
    )
    progress.add_argument(
        "--feed", action="store_true", help="show recent lesson completions"
    )
    progress.add_argument(
        "--limit",
        type=int,
        default=20,
        help="number of feed events to show (default: 20)",
    )
    progress.set_defaults(function=command_progress)

    submit = subparsers.add_parser(
        "submit", help="submit a completed lesson to Boot.dev"
    )
    submit.add_argument(
        "lesson",
        nargs="?",
        help="lesson UUID or Boot.dev lesson URL (default: the local lesson)",
    )
    submit.add_argument(
        "-a",
        "--answer",
        action="append",
        default=[],
        help="multiple-choice answer (repeat once per question)",
    )
    submit.add_argument("--input", help="text answer or code lesson input")
    submit.add_argument("--input-file", help="read the answer from a file")
    submit.add_argument("--repo", help="git repository URL for GitHub checks lessons")
    submit.add_argument(
        "--command",
        action="append",
        default=[],
        help="shell command for shell lessons (repeat once per command)",
    )
    submit.add_argument(
        "--image",
        default="ubuntu:24.04",
        help="container image for shell lessons (default: ubuntu:24.04)",
    )
    submit.add_argument(
        "--runtime",
        choices=("auto", "native", "docker", "podman", "wsl"),
        default="auto",
        help="Linux runtime for shell lessons (default: auto)",
    )
    submit.add_argument(
        "--directory",
        default=".",
        help="directory containing the local lesson files (default: .)",
    )
    submit.add_argument(
        "--dry-run",
        action="store_true",
        help="print the request JSON without sending it",
    )
    submit.set_defaults(function=command_submit)

    run = subparsers.add_parser(
        "run", help="run a code lesson locally and check its output or tests"
    )
    run.add_argument("lesson", help="lesson UUID or Boot.dev lesson URL")
    run.add_argument(
        "--directory",
        default=".",
        help="directory containing the local lesson files (default: .)",
    )
    run.add_argument(
        "--all",
        action="store_true",
        help="include submit-only test cases (the web Submit button runs these)",
    )
    run.add_argument(
        "--submit",
        action="store_true",
        help="submit the lesson after it passes locally",
    )
    run.add_argument("--repo", help="git repository URL for GitHub checks lessons")
    run.add_argument("--input", help="text input for GitHub checks lessons")
    run.add_argument(
        "--command",
        action="append",
        default=[],
        help="shell command for shell lessons (repeat once per command)",
    )
    run.add_argument(
        "--image",
        default="ubuntu:24.04",
        help="container image for shell lessons (default: ubuntu:24.04)",
    )
    run.add_argument(
        "--runtime",
        choices=("auto", "native", "docker", "podman", "wsl"),
        default="auto",
        help="Linux runtime for shell lessons (default: auto)",
    )
    run.add_argument(
        "--dry-run",
        action="store_true",
        help="print the submission JSON without sending it",
    )
    run.set_defaults(function=command_run)

    doctor = subparsers.add_parser(
        "doctor", help="check the tools and files a lesson needs locally"
    )
    doctor.add_argument("lesson", help="lesson UUID or Boot.dev lesson URL")
    doctor.add_argument(
        "--directory",
        default=".",
        help="directory containing the local lesson files (default: .)",
    )
    doctor.add_argument("--json", action="store_true", help="print JSON")
    doctor.set_defaults(function=command_doctor)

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
        "init", help="download the first lesson in a course"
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
        ("next", "download the next lesson to the current directory"),
        ("prev", "download the previous lesson to the current directory"),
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
    choice.add_argument(
        "--submit",
        action="store_true",
        help="submit the answers to Boot.dev after running",
    )
    choice.set_defaults(function=command_choice)

    text = subparsers.add_parser("text", help="run a text-input lesson locally")
    text.add_argument("lesson", help="lesson UUID or Boot.dev lesson URL")
    text.add_argument(
        "--submit",
        action="store_true",
        help="submit the response to Boot.dev after running",
    )
    text.set_defaults(function=command_text)

    shell = subparsers.add_parser("shell", help="run a shell lesson locally")
    shell.add_argument("lesson", help="lesson UUID or Boot.dev lesson URL")
    shell.add_argument("--directory", default=".", help="local working directory")
    shell.add_argument(
        "--command",
        action="append",
        default=[],
        help="run shell command(s) instead of opening an interactive shell (repeatable)",
    )
    shell.add_argument(
        "--submit",
        action="store_true",
        help="run the commands, match them to lesson checks, and submit",
    )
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
        result = args.function(args)
    except subprocess.CalledProcessError as error:
        command = error.cmd if isinstance(error.cmd, str) else " ".join(error.cmd)
        print(f"error: command failed ({error.returncode}): {command}", file=sys.stderr)
        return 1
    except (RuntimeError, KeyError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0 if result is None else int(result)


if __name__ == "__main__":
    raise SystemExit(main())
