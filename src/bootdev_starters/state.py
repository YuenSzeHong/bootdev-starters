"""Local lesson state: current-lesson detection and navigation."""

from __future__ import annotations

import difflib
import json
from pathlib import Path

from .api import course_lessons, course_payload, lesson_payload
from .content import (
    print_free_lesson_notice,
    print_local_progress_notice,
    write_lesson,
)
from .runners import maybe_run_lesson, print_task_type_notice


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
