"""Boot.dev public API calls."""

from __future__ import annotations

from typing import cast

from .config import API_ROOT
from .http import fetch_json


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
    if not isinstance(payload, dict):
        raise RuntimeError("Unexpected lesson response from Boot.dev")
    lesson = cast(dict[str, object], payload).get("lesson")
    if not isinstance(lesson, dict):
        raise RuntimeError("Unexpected lesson response from Boot.dev")
    return lesson


def course_payload(course_id: str) -> dict:
    payload = fetch_json(f"{API_ROOT}/courses/{resolve_course_id(course_id)}")
    if not isinstance(payload, dict):
        raise RuntimeError("Unexpected course response from Boot.dev")
    return payload


def course_lessons(course: dict) -> list[tuple[dict, str]]:
    result = []
    for chapter in course.get("chapters", []):
        for lesson in chapter.get("lessons") or []:
            result.append((lesson, chapter.get("slug", "chapter")))
    return result
