#!/usr/bin/env python3
"""Download Boot.dev starter files without downloading solutions."""

from __future__ import annotations

import argparse
import difflib
import html
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlparse
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

API_ROOT = "https://api.boot.dev/v1"
DEFAULT_COURSE = "8926592f-99b6-4398-a02f-f52e20677f64"


def fetch_json(url: str) -> object:
    request = Request(url, headers={"User-Agent": "bootdev-starters/1.0"})
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)
    except HTTPError as error:
        raise RuntimeError(f"Boot.dev returned HTTP {error.code} for {url}") from error
    except URLError as error:
        raise RuntimeError(f"Could not reach Boot.dev: {error.reason}") from error


def post_json(url: str, payload: dict, headers: dict[str, str]) -> dict:
    request_headers = {"Content-Type": "application/json", **headers}
    request = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=request_headers,
        method="POST",
    )
    try:
        with urlopen(request, timeout=120) as response:
            result = json.load(response)
    except HTTPError as error:
        raise RuntimeError(f"LLM provider returned HTTP {error.code}") from error
    except URLError as error:
        raise RuntimeError(f"Could not reach LLM provider: {error.reason}") from error
    if not isinstance(result, dict):
        raise RuntimeError("Unexpected response from LLM provider")
    return result


def api_id(value: str) -> str:
    return value.rstrip("/").rsplit("/", 1)[-1]


def course_overview() -> list[dict]:
    payload = fetch_json(f"{API_ROOT}/static/courses/overview")
    if not isinstance(payload, list):
        raise RuntimeError("Unexpected course overview response from Boot.dev")
    return [course for course in payload if isinstance(course, dict)]


def resolve_course_id(value: str) -> str:
    candidate = api_id(value)
    if len(candidate) == 36 and candidate.count("-") == 4:
        return candidate
    for course in course_overview():
        names = [course.get("uuid"), course.get("slug"), *(course.get("slugAliases") or [])]
        if candidate in names:
            return course["uuid"]
    raise RuntimeError(f"Could not find Boot.dev course: {value}")


def lesson_payload(lesson_id: str) -> dict:
    payload = fetch_json(f"{API_ROOT}/static/lessons/{api_id(lesson_id)}")
    if not isinstance(payload, dict) or not isinstance(payload.get("lesson"), dict):
        raise RuntimeError("Unexpected lesson response from Boot.dev")
    return payload["lesson"]


def course_payload(course_id: str) -> dict:
    payload = fetch_json(f"{API_ROOT}/courses/{resolve_course_id(course_id)}")
    if not isinstance(payload, dict):
        raise RuntimeError("Unexpected course response from Boot.dev")
    return payload


def starter_files(lesson: dict) -> list[dict]:
    for data_key, data in lesson.items():
        if not data_key.startswith("lessonData") or not isinstance(data, dict):
            continue
        files = data.get("starterFiles") or []
        if files:
            return [
                file
                for file in files
                if isinstance(file, dict) and file.get("isHidden") is not True
            ]
    return []


def lesson_readme(lesson: dict) -> str:
    for data_key, data in lesson.items():
        if data_key.startswith("lessonData") and isinstance(data, dict):
            readme = data.get("readme")
            if isinstance(readme, str) and readme:
                rendered = render_pointer_memory_widgets(re.sub(
                    r"!\[([^\]]*)\]\(([^)\s]+\.mp4(?:\?[^)\s]*)?)\)",
                    lambda match: (
                        '<video controls preload="metadata" width="100%">\n'
                        f'  <source src="{html.escape(match.group(2), quote=True)}" '
                        'type="video/mp4">\n'
                        f'  {html.escape(match.group(1) or "Play video")}\n'
                        "</video>"
                    ),
                    readme,
                    flags=re.IGNORECASE,
                ))
                if re.search(r"```widget\s+[A-Za-z0-9_-]+", readme, re.IGNORECASE):
                    lesson_url = lesson.get("canonicalURL")
                    if not isinstance(lesson_url, str) or not lesson_url:
                        course_slug = lesson.get("courseSlug")
                        lesson_url = (
                            f"https://www.boot.dev/courses/{course_slug}"
                            if isinstance(course_slug, str) and course_slug
                            else "https://www.boot.dev"
                        )
                    notice = (
                        "> **Interactive Boot.dev widgets:** "
                        f"[Open this course on Boot.dev]({lesson_url}) "
                        "to explore the original interactive widgets. "
                        "A static local representation is shown below.\n\n"
                    )
                    return notice + rendered
                return rendered
    return ""


def render_pointer_memory_widgets(readme: str) -> str:
    pattern = re.compile(
        r"```widget\s+([A-Za-z0-9_-]+)\s*\n(.*?)\n```",
        flags=re.IGNORECASE | re.DOTALL,
    )

    def replace(match: re.Match[str]) -> str:
        widget_type = match.group(1).lower()
        try:
            widget = json.loads(match.group(2))
        except json.JSONDecodeError:
            return match.group(0)
        if not isinstance(widget, dict):
            return match.group(0)

        renderers = {
            "pointer-memory": render_pointer_memory,
            "pointer-arithmetic": render_pointer_arithmetic,
            "function-call": render_function_call,
            "binary-place-value": render_binary_place_value,
            "bitwise-operations": render_bitwise_operations,
            "sequence-slicing": render_sequence_slicing,
            "table-join": render_table_join,
        }
        renderer = renderers.get(widget_type)
        return renderer(widget) if renderer else match.group(0)

    return pattern.sub(replace, readme)


def text(value: object) -> str:
    return html.escape(str(value))


def widget_details(title: object, body: str) -> str:
    return f"<details open>\n<summary><strong>{text(title)}</strong></summary>\n\n{body}\n</details>"


def render_table(headers: list[str], rows: list[list[object]]) -> str:
    head = "".join(f"<th>{text(header)}</th>" for header in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{text(value)}</td>" for value in row) + "</tr>"
        for row in rows
    )
    return f"<table>\n<thead><tr>{head}</tr></thead>\n<tbody>{body}</tbody>\n</table>"


def render_pointer_memory(widget: dict) -> str:
    cells = widget.get("cells")
    if not isinstance(cells, list):
        return ""
    rows = [
        [cell.get(column, "") for column in ("name", "type", "value", "address")]
        for cell in cells
        if isinstance(cell, dict)
    ]
    return widget_details(
        widget.get("title", "Pointer memory"),
        render_table(["Name", "Type", "Value", "Address"], rows),
    )


def render_pointer_arithmetic(widget: dict) -> str:
    values = widget.get("values")
    if not isinstance(values, list):
        return ""
    rows = [[index, value, f"{int(widget.get('startAddress', '0x0'), 16) + index * int(widget.get('elementSize', 1)):#x}"]
            for index, value in enumerate(values)]
    summary = (
        f"<p><code>{text(widget.get('baseAddress', ''))} "
        f"{text(widget.get('operator', '+'))} {text(widget.get('offset', ''))}</code> "
        f"(element size: {text(widget.get('elementSize', ''))})</p>"
    )
    return widget_details(
        "Pointer arithmetic",
        summary + render_table(["Index", "Value", "Address"], rows),
    )


def render_function_call(widget: dict) -> str:
    code = widget.get("code")
    if not isinstance(code, list):
        return ""
    body = ""
    if widget.get("description"):
        body += f"<p>{text(widget['description'])}</p>\n"
    body += f"<pre><code>{html.escape(chr(10).join(map(str, code)))}</code></pre>"
    return widget_details(widget.get("title", "Function call"), body)


def render_binary_place_value(widget: dict) -> str:
    bits = widget.get("bits")
    if not isinstance(bits, str):
        return ""
    places = [2 ** index for index in range(len(bits) - 1, -1, -1)]
    return widget_details(
        widget.get("title", "Binary place value"),
        render_table(["Bit"] * len(bits), [list(bits), places]),
    )


def render_bitwise_operations(widget: dict) -> str:
    left, right = widget.get("left"), widget.get("right")
    if not isinstance(left, str) or not isinstance(right, str):
        return ""
    result = "".join(
        "1" if (
            (a == "1" and b == "1")
            if widget.get("operator") == "and"
            else (a == "1" or b == "1")
        ) else "0"
        for a, b in zip(left, right)
    )
    return widget_details(
        widget.get("title", "Bitwise operation"),
        render_table(["Left", "Right", "Result"], [[left, right, result]]),
    )


def render_sequence_slicing(widget: dict) -> str:
    slice_data = widget.get("slice")
    if not isinstance(slice_data, dict):
        return ""
    start = slice_data.get("start", "")
    stop = slice_data.get("stop", "")
    step = slice_data.get("step")
    expression = f"{start}:{stop}" + (f":{step}" if step is not None else "")
    return widget_details(
        "Sequence slicing",
        f"<p><code>{text(widget.get('dialect', ''))}[{text(expression)}]</code></p>",
    )


def render_table_join(widget: dict) -> str:
    tables = []
    for side in ("leftTable", "rightTable"):
        table = widget.get(side)
        if not isinstance(table, dict) or not isinstance(table.get("columns"), list):
            return ""
        rows = [
            [row.get(column, "") for column in table["columns"]]
            for row in table.get("rows", [])
            if isinstance(row, dict)
        ]
        tables.append(
            f"<p><strong>{text(table.get('name', side))}</strong></p>"
            + render_table(table["columns"], rows)
        )
    return widget_details(
        f"Table join on {widget.get('joinKey', '')}",
        "\n".join(tables),
    )


def download_readme_videos(readme: str, output: Path, force: bool) -> str:
    pattern = re.compile(
        r"https?://[^)\s\"']+\.mp4(?:\?[^)\s\"']*)?",
        flags=re.IGNORECASE,
    )

    downloaded: set[Path] = set()

    def replace(match: re.Match[str]) -> str:
        url = match.group(0)
        parsed = urlparse(url)
        filename = Path(unquote(parsed.path)).name
        if not filename:
            return match.group(0)
        destination = output / filename
        if destination.exists() and not force and destination not in downloaded:
            raise RuntimeError(f"Refusing to overwrite {destination}; use --force")
        if destination not in downloaded:
            try:
                request = Request(url, headers={"User-Agent": "bootdev-starters/1.0"})
                with urlopen(request, timeout=120) as response:
                    destination.write_bytes(response.read())
            except (HTTPError, URLError, OSError) as error:
                raise RuntimeError(
                    f"Could not download lesson video {url}: {error}"
                ) from error
            downloaded.add(destination)
            print(destination)
        return filename

    return pattern.sub(replace, readme)


def lesson_files_for_detection(lesson: dict) -> list[dict]:
    files: list[dict] = []

    def visit(value: object) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                if key in {"starterFiles", "solutionFiles"} and isinstance(child, list):
                    files.extend(file for file in child if isinstance(file, dict))
                else:
                    visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(lesson)
    return files


def safe_file_path(root: Path, name: str) -> Path:
    relative = PurePosixPath(name)
    if relative.is_absolute() or ".." in relative.parts:
        raise RuntimeError(f"Unsafe starter file path: {name}")
    return root.joinpath(*relative.parts)


def write_lesson(
    lesson: dict, output: Path, force: bool, include_readme: bool = False
) -> int:
    files = starter_files(lesson)
    readme = lesson_readme(lesson) if include_readme else ""
    if readme:
        output.mkdir(parents=True, exist_ok=True)
        readme = download_readme_videos(readme, output, force)
    if not files and not readme:
        print(f"{lesson.get('slug', lesson.get('uuid'))}: no starter files")
        return 0

    destinations: list[tuple[Path, str]] = []
    for file in files:
        name = file.get("name")
        content = file.get("content")
        if not isinstance(name, str) or not isinstance(content, str):
            raise RuntimeError("Starter file is missing a name or string content")
        destination = safe_file_path(output, name)
        if destination.exists() and not force:
            raise RuntimeError(f"Refusing to overwrite {destination}; use --force")
        destinations.append((destination, content))
    if readme:
        destination = output / "README.md"
        if destination.exists() and not force:
            raise RuntimeError(f"Refusing to overwrite {destination}; use --force")
        destinations.append((destination, readme))

    for destination, content in destinations:
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(content, encoding="utf-8")
        print(destination)
    return len(destinations)


def print_free_lesson_notice(lesson: dict) -> bool:
    if lesson.get("isFree") is not True:
        return False
    course_slug = lesson.get("courseSlug", "")
    course_url = f"https://www.boot.dev/courses/{course_slug}" if course_slug else "https://www.boot.dev"
    print(f"{lesson.get('title', lesson.get('slug', 'This lesson'))} is free; complete it on Boot.dev: {course_url}")
    return True


def print_all_free_course_notice(course: dict, lessons: list[tuple[dict, str]]) -> bool:
    if not lessons or not all(lesson.get("isFree") is True for lesson, _ in lessons):
        return False
    course_url = f"https://www.boot.dev/courses/{course.get('slug', '')}"
    print(
        f"All lessons in {course.get('title', course.get('slug', 'this course'))} "
        f"are free; complete them on Boot.dev: {course_url}"
    )
    return True


def print_local_progress_notice() -> None:
    print("Note: local work is not submitted to Boot.dev or counted as course progress.")


def run_shell_lesson(
    directory: Path,
    commands: list[str],
    image: str,
    runtime: str,
    install_wsl: bool = False,
) -> None:
    command = "\n".join(commands)
    if runtime == "auto":
        if shutil.which("docker"):
            runtime = "docker"
        elif shutil.which("podman"):
            runtime = "podman"
        elif sys.platform.startswith("linux"):
            runtime = "native"
        elif os.name == "nt" and shutil.which("wsl.exe"):
            runtime = "wsl"
        elif os.name == "nt":
            if install_wsl or input(
                "No Linux runtime was found. Install WSL2 now with "
                "'wsl --install'? [y/N] "
            ).strip().lower() in {"y", "yes"}:
                subprocess.run(["wsl.exe", "--install"], check=True)
                raise RuntimeError(
                    "WSL2 installation was started. Restart Windows if requested, "
                    "then rerun this lesson with --runtime wsl."
                )
            raise RuntimeError(
                "A Linux runtime is required. Install WSL2 with 'wsl --install', "
                "or rerun after installing Docker or Podman."
            )
        else:
            raise RuntimeError(
                "No supported Linux runtime found. Install Docker or Podman; "
                "Linux users can use --runtime native, and Windows users can "
                "install WSL2."
            )

    if runtime == "native":
        if not sys.platform.startswith("linux"):
            raise RuntimeError("--runtime native is only supported on Linux")
        subprocess.run(["bash", "-lc", command], cwd=directory, check=True)
        return

    if runtime in {"docker", "podman"}:
        if not shutil.which(runtime):
            raise RuntimeError(f"{runtime} is not installed or not on PATH")
        runtime_args = [
            runtime,
            "run",
            "--rm",
            "--mount",
            f"type=bind,src={directory},dst=/home/user",
            "--workdir",
            "/home/user",
            image,
        ]
        subprocess.run(runtime_args + ["bash", "-lc", command], check=True)
        return

    if runtime == "wsl":
        if not shutil.which("wsl.exe"):
            raise RuntimeError("WSL2 is required on Windows; install it with: wsl --install")
        wsl_directory = subprocess.run(
            ["wsl.exe", "wslpath", "-a", str(directory)],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        subprocess.run(
            ["wsl.exe", "--cd", wsl_directory, "--", "bash", "-lc", command],
            check=True,
        )
        return

    raise RuntimeError(f"Unsupported Linux runtime: {runtime}")


def print_task_type_notice(lesson: dict, lesson_ref: str | None = None) -> None:
    task_type = lesson.get("type")
    if task_type in {"type_cli", "type_github_checks"}:
        print(
            "This lesson requires Boot.dev cloud checks and cannot be completed "
            "or submitted by this CLI."
        )
        return

    command_by_type = {
        "type_choice": "choice",
        "type_text_input": "text",
        "type_shell": "shell",
        "type_interview_chat": "interview",
    }
    command = command_by_type.get(task_type)
    if command:
        reference = lesson_ref or lesson.get("uuid") or lesson.get("slug")
        print(
            f"This is a {task_type.removeprefix('type_').replace('_', ' ')} lesson. "
            f"Run it locally with: bootdev-starters {command} {reference}"
        )


def maybe_run_lesson(lesson: dict, lesson_ref: str, force: bool = False) -> None:
    command_by_type = {
        "type_choice": "choice",
        "type_text_input": "text",
        "type_shell": "shell",
        "type_interview_chat": "interview",
    }
    command = command_by_type.get(lesson.get("type"))
    if not command:
        return

    suggestion = f"bootdev-starters {command} {lesson_ref}"
    if not force:
        interactive_terminal = sys.stdin.isatty() and (
            sys.stdout.isatty() or sys.stderr.isatty()
        )
        if not interactive_terminal:
            return
        print(
            f"Run this lesson now? [{suggestion}] [y/N] ",
            end="",
            file=sys.stderr,
            flush=True,
        )
        answer = input().strip().lower()
        if answer not in {"y", "yes"}:
            return

    interactive_output = None if sys.stdout.isatty() else sys.stderr
    subprocess.run(
        [sys.executable, __file__, command, lesson_ref],
        check=True,
        stdout=interactive_output,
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


def course_lessons(course: dict) -> list[tuple[dict, str]]:
    result = []
    for chapter in course.get("chapters", []):
        for lesson in chapter.get("lessons") or []:
            result.append((lesson, chapter.get("slug", "chapter")))
    return result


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
        count = save_course_lesson(
            course, lesson, chapter_slug, output, args.force,
            True, "Initialized", args.run,
        )
        return 0
    raise RuntimeError(f"Course has no paid lessons: {args.course}")


def lesson_score(lesson: dict, root: Path) -> float:
    score = 0.0
    for file in lesson_files_for_detection(lesson):
        name = file.get("name")
        content = file.get("content")
        if not isinstance(name, str) or not isinstance(content, str):
            continue
        local_file = root / name
        if local_file.is_file():
            score = max(
                score,
                difflib.SequenceMatcher(
                    None, local_file.read_text(encoding="utf-8"), content
                ).ratio(),
            )
    return score


def current_lesson(
    course: dict, directory: str
) -> tuple[int, dict, str, dict]:
    root = Path(directory).resolve()
    marker_path = root / ".bootdev-current"
    if marker_path.is_file():
        try:
            marker_text = marker_path.read_text(encoding="utf-8").strip()
        except (OSError, json.JSONDecodeError) as error:
            raise RuntimeError(f"Could not read {marker_path}: {error}") from error
        marker_lesson_uuid = None
        try:
            marker = json.loads(marker_text)
        except json.JSONDecodeError:
            marker = marker_text
        if isinstance(marker, dict) and isinstance(marker.get("lessonUUID"), str):
            marker_lesson_uuid = marker["lessonUUID"]
        elif isinstance(marker, dict) and isinstance(marker.get("lesson"), str):
            marker_course = marker.get("course")
            marker_path = marker["lesson"]
            if not marker_course or marker_course == course.get("slug"):
                for index, (lesson, chapter_slug) in enumerate(course_lessons(course)):
                    lesson_path = f"{chapter_slug}/{lesson.get('slug', '')}"
                    if lesson_path == marker_path:
                        marker_lesson_uuid = lesson.get("uuid")
                        break
        elif isinstance(marker, str) and marker:
            marker_course = None
            if "\t" in marker:
                marker_course, marker = marker.split("\t", 1)
            for index, (lesson, chapter_slug) in enumerate(course_lessons(course)):
                lesson_path = f"{chapter_slug}/{lesson.get('slug', '')}"
                if (not marker_course or marker_course == course.get("slug")) and lesson_path == marker:
                    marker_lesson_uuid = lesson.get("uuid")
                    break
        if marker_lesson_uuid:
            for index, (lesson, chapter_slug) in enumerate(course_lessons(course)):
                if lesson.get("uuid") == marker_lesson_uuid:
                    return index, lesson, chapter_slug, lesson_payload(lesson["uuid"])

    current: tuple[int, float, dict, str, dict] | None = None
    for index, (lesson, chapter_slug) in enumerate(course_lessons(course)):
        detail = lesson_payload(lesson["uuid"])
        score = lesson_score(detail, root)
        if score >= 0.5 and (current is None or score > current[1]):
            current = (index, score, lesson, chapter_slug, detail)
    if current is None:
        raise RuntimeError(
            f"Could not find the current lesson in {root}; "
            "run init first or provide the correct directory"
        )
    return current[0], current[2], current[3], current[4]


def marker_course(directory: str) -> str | None:
    marker_path = Path(directory).resolve() / ".bootdev-current"
    if not marker_path.is_file():
        return None
    try:
        marker_text = marker_path.read_text(encoding="utf-8").strip()
    except OSError as error:
        raise RuntimeError(f"Could not read {marker_path}: {error}") from error
    try:
        marker = json.loads(marker_text)
    except json.JSONDecodeError:
        marker = marker_text
    if isinstance(marker, dict):
        course = marker.get("course")
        return course if isinstance(course, str) and course else None
    if isinstance(marker, str) and "\t" in marker:
        course, _ = marker.split("\t", 1)
        return course or None
    return None


def requested_course(value: str | None, directory: str) -> dict:
    course_ref = value or marker_course(directory)
    if not course_ref:
        raise RuntimeError(
            "A course is required when .bootdev-current does not contain one"
        )
    return course_payload(course_ref)


def downloadable_lesson(
    lessons: list[tuple[dict, str]], start: int, step: int
) -> tuple[dict, str] | None:
    for index in range(start, len(lessons)) if step > 0 else range(start, -1, -1):
        lesson, chapter_slug = lessons[index]
        if lesson.get("isFree") is not True:
            return lesson, chapter_slug
    return None


def save_course_lesson(
    course: dict,
    lesson: dict,
    chapter_slug: str,
    output: Path,
    force: bool,
    include_readme: bool,
    action: str,
    run: bool = False,
) -> int:
    detail = lesson_payload(lesson["uuid"])
    if print_free_lesson_notice(detail):
        return 0
    print_task_type_notice(detail, lesson["uuid"])
    lesson_output = output
    count = write_lesson(detail, lesson_output, force, include_readme)
    output.mkdir(parents=True, exist_ok=True)
    (output / ".bootdev-current").write_text(
        f"{course.get('slug', course.get('uuid', ''))}\t"
        f"{chapter_slug}/{lesson.get('slug', lesson.get('uuid', ''))}\n",
        encoding="utf-8",
    )
    print(
        f"{action} {course.get('title', course['slug'])} "
        f"with {lesson.get('title', lesson['slug'])}"
    )
    if count:
        print_local_progress_notice()
        maybe_run_lesson(lesson, lesson["uuid"], run)
    return count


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


def lesson_data(lesson: dict, payload_name: str) -> dict:
    data = lesson.get(payload_name)
    if not isinstance(data, dict):
        raise RuntimeError(f"Lesson is not a {payload_name} lesson")
    return data


def command_choice(args: argparse.Namespace) -> int:
    lesson = lesson_payload(args.lesson)
    if print_free_lesson_notice(lesson):
        return 0
    data = lesson_data(lesson, "lessonDataMultipleChoice")
    questions = data.get("questions") or []
    score = 0
    for number, question in enumerate(questions, 1):
        print(f"\n{number}. {question['question']}")
        for option_number, answer in enumerate(question.get("answers") or [], 1):
            print(f"  {option_number}. {answer}")
        selected = input("Answer: ").strip()
        try:
            answer = question["answers"][int(selected) - 1]
        except (ValueError, IndexError):
            answer = ""
        if answer == question.get("answer"):
            print("Correct")
            score += 1
        else:
            print(f"Incorrect. Expected: {question.get('answer')}")
    print(f"Score: {score}/{len(questions)}")
    print_local_progress_notice()
    return 0


def command_text(args: argparse.Namespace) -> int:
    lesson = lesson_payload(args.lesson)
    if print_free_lesson_notice(lesson):
        return 0
    data = lesson_data(lesson, "lessonDataTextInput")
    print(data.get("readme", ""))
    input("\nResponse (local only): ")
    print("This response was not submitted to Boot.dev.")
    return 0


def command_shell(args: argparse.Namespace) -> int:
    lesson = lesson_payload(args.lesson)
    if print_free_lesson_notice(lesson):
        return 0
    data = lesson_data(lesson, "lessonDataShell")
    shell_data = data.get("shellData")
    if shell_data is None:
        shell_data = {}
    if not isinstance(shell_data, dict):
        raise RuntimeError("Unsupported shellData format")
    directory = Path(args.directory).expanduser().resolve()
    directory.mkdir(parents=True, exist_ok=True)
    print(data.get("readme", ""))
    print(f"\nLocal shell directory: {directory}")

    init_commands = []
    if args.run_init:
        init_commands = shell_data.get("initCommands") or []
        if isinstance(init_commands, str):
            init_commands = [init_commands]
        if not isinstance(init_commands, list) or not all(isinstance(command, str) for command in init_commands):
            raise RuntimeError("Unsupported shell initCommands format")
    container_command = []
    if init_commands:
        container_command.extend(init_commands)
    if args.command:
        container_command.append(args.command)
    if args.command:
        run_shell_lesson(
            directory, container_command, args.image, args.runtime, args.install_wsl
        )
    else:
        if container_command:
            container_command.append("exec bash -i")
        else:
            container_command = ["exec bash -i"]
        run_shell_lesson(
            directory, container_command, args.image, args.runtime, args.install_wsl
        )
    print_local_progress_notice()
    return 0


def run_llm(messages: list[dict[str, str]], args: argparse.Namespace) -> str | None:
    provider = args.llm_provider
    if provider == "auto":
        if args.llm_command:
            provider = "command"
        elif os.getenv("OPENAI_API_KEY"):
            provider = "openai"
        elif os.getenv("ANTHROPIC_API_KEY"):
            provider = "anthropic"
        else:
            return None

    if provider == "command":
        if not args.llm_command:
            raise RuntimeError("--llm-provider command requires --llm-command")
        prompt = "\n\n".join(
            f"{message['role'].capitalize()}:\n{message['content']}"
            for message in messages
        )
        try:
            result = subprocess.run(
                shlex.split(args.llm_command),
                input=prompt,
                text=True,
                capture_output=True,
                check=False,
            )
        except OSError as error:
            raise RuntimeError(f"Could not run LLM command: {error}") from error
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or "LLM command failed")
        return result.stdout

    if provider == "openai":
        api_key = os.getenv("OPENAI_API_KEY")
        base_url = args.llm_base_url or os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
        local_base_url = base_url.startswith(("http://localhost", "http://127.0.0.1", "http://[::1]"))
        if not api_key and not local_base_url:
            raise RuntimeError("OPENAI_API_KEY is required for remote OpenAI-compatible providers")
        payload = {
            "model": args.llm_model or "gpt-4o-mini",
            "messages": messages,
        }
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        result = post_json(
            base_url.rstrip("/") + "/chat/completions",
            payload,
            headers,
        )
        try:
            return result["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as error:
            raise RuntimeError("Unexpected OpenAI-compatible response") from error

    if provider == "anthropic":
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is required for the anthropic provider")
        base_url = args.llm_base_url or "https://api.anthropic.com/v1"
        payload = {
            "model": args.llm_model or "claude-3-5-sonnet-latest",
            "max_tokens": 800,
            "messages": [message for message in messages if message["role"] != "system"],
        }
        system_message = next(
            (message["content"] for message in messages if message["role"] == "system"),
            None,
        )
        if system_message:
            payload["system"] = system_message
        result = post_json(
            base_url.rstrip("/") + "/messages",
            payload,
            {
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
            },
        )
        try:
            return result["content"][0]["text"]
        except (KeyError, IndexError, TypeError) as error:
            raise RuntimeError("Unexpected Anthropic response") from error

    if provider == "ollama":
        base_url = args.llm_base_url or "http://localhost:11434"
        result = post_json(
            base_url.rstrip("/") + "/api/chat",
            {
                "model": args.llm_model or "llama3.2",
                "messages": messages,
                "stream": False,
            },
            {},
        )
        try:
            return result["message"]["content"]
        except (KeyError, TypeError) as error:
            raise RuntimeError("Unexpected Ollama response") from error

    raise RuntimeError(f"Unsupported LLM provider: {provider}")


def command_interview(args: argparse.Namespace) -> int:
    lesson = lesson_payload(args.lesson)
    if print_free_lesson_notice(lesson):
        return 0
    data = lesson_data(lesson, "lessonDataInterviewChat")
    student_prompt = data.get("studentPrompt", "")
    acceptance_criteria = data.get("acceptanceCriteria") or ""
    print(student_prompt)
    if not args.llm_command and args.llm_provider == "auto" and not (
        os.getenv("OPENAI_API_KEY") or os.getenv("ANTHROPIC_API_KEY")
    ):
        print("No LLM configured; response was not submitted to Boot.dev.")
        return 0

    system_prompt = (
        "Act as a supportive technical interviewer. Continue this interview. "
        "Evaluate the latest response. If it fully satisfies the prompt and "
        "acceptance criteria, end your response with the exact marker "
        "<INTERVIEW_COMPLETE> on its own line. Otherwise ask one useful "
        "follow-up question and do not use that marker. Keep feedback concise."
    )
    if acceptance_criteria:
        system_prompt += f"\n\nAcceptance criteria:\n{acceptance_criteria}"
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": student_prompt},
    ]
    turn = 1
    while True:
        response = input(f"\nYour response ({turn}, /quit to stop): ")
        if response.strip().lower() == "/quit":
            print("Interview stopped by user.")
            return 0
        messages.append({"role": "user", "content": response})
        feedback = run_llm(messages, args)
        feedback = feedback or "No feedback returned."
        complete = "<INTERVIEW_COMPLETE>" in feedback
        feedback = feedback.replace("<INTERVIEW_COMPLETE>", "").rstrip()
        print("\nLLM feedback:\n" + feedback)
        if complete:
            print("\nInterview complete.")
            print_local_progress_notice()
            return 0
        messages.append({"role": "assistant", "content": feedback})
        turn += 1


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
