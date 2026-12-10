"""Lesson content: starter files, README rendering, and local writes."""

from __future__ import annotations

import html
import json
import re
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlparse

import httpx

from .config import USER_AGENT


def lesson_files(lesson: dict, *, include_hidden: bool = False) -> list[dict]:
    for data_key, data in lesson.items():
        if not data_key.startswith("lessonData") or not isinstance(data, dict):
            continue
        files = data.get("starterFiles") or []
        if files:
            return [
                entry
                for entry in files
                if isinstance(entry, dict)
                and (include_hidden or entry.get("isHidden") is not True)
            ]
    return []


def starter_files(lesson: dict) -> list[dict]:
    return lesson_files(lesson)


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
        for a, b in zip(left, right, strict=False)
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
                response = httpx.get(
                    url,
                    headers={"User-Agent": USER_AGENT},
                    timeout=120.0,
                    follow_redirects=True,
                )
                response.raise_for_status()
                destination.write_bytes(response.content)
            except (httpx.HTTPError, OSError) as error:
                raise RuntimeError(
                    f"Could not download lesson video {url}: {error}"
                ) from error
            downloaded.add(destination)
            print(destination)
        return filename

    return pattern.sub(replace, readme)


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


def print_free_lesson_notice(lesson: dict) -> None:
    """Mention that a lesson is free without blocking local use."""
    if lesson.get("isFree") is not True:
        return
    print(
        "Note: this lesson is free on Boot.dev; local runs and submissions "
        "work the same here."
    )


def print_free_course_notice(course: dict, lessons: list[tuple[dict, str]]) -> None:
    """Mention that a whole course is free without blocking local use."""
    if not lessons or not all(lesson.get("isFree") is True for lesson, _ in lessons):
        return
    print(
        f"Note: all lessons in "
        f"{course.get('title', course.get('slug', 'this course'))} are free on "
        "Boot.dev; local runs and submissions work the same here."
    )


def print_local_progress_notice() -> None:
    print("Note: local work is not submitted to Boot.dev or counted as course progress.")


def lesson_data(lesson: dict, payload_name: str) -> dict:
    data = lesson.get(payload_name)
    if not isinstance(data, dict):
        raise RuntimeError(f"Lesson is not a {payload_name} lesson")
    return data
