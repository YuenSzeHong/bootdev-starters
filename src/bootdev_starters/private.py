"""Authenticated Boot.dev endpoints: user, progress, and completion data."""

from __future__ import annotations

from .auth import Session
from .http import HTTPError


def current_user(session: Session) -> dict:
    payload = session.request("GET", "/v1/users/me")
    if not isinstance(payload, dict):
        raise RuntimeError("Unexpected user response from Boot.dev")
    return payload


def dashboard_content(session: Session, course_uuid: str | None = None) -> dict:
    params = {"courseUUID": course_uuid} if course_uuid else None
    payload = session.request("GET", "/v1/dashboard_content", params=params)
    if not isinstance(payload, dict):
        raise RuntimeError("Unexpected dashboard response from Boot.dev")
    return payload


def course_progress_by_lesson(session: Session, lesson_uuid: str) -> dict:
    payload = session.request(
        "GET", f"/v1/course_progress_by_lesson/{lesson_uuid}"
    )
    if not isinstance(payload, dict):
        raise RuntimeError("Unexpected course progress response from Boot.dev")
    return payload


def next_cli_lesson(session: Session) -> dict | None:
    try:
        payload = session.request("GET", "/v1/lessons/next_cli")
    except HTTPError as error:
        if error.status_code == 404:
            return None
        raise
    if payload is not None and not isinstance(payload, dict):
        raise RuntimeError("Unexpected next CLI lesson response from Boot.dev")
    return payload


def lesson_completion_feed(session: Session) -> list[dict]:
    payload = session.request("GET", "/v1/lesson_completion_feed")
    if not isinstance(payload, list):
        raise RuntimeError("Unexpected lesson completion feed from Boot.dev")
    return [event for event in payload if isinstance(event, dict)]


def user_lesson_data(session: Session, lesson_uuid: str) -> dict:
    payload = session.request("GET", f"/v1/users/lessons/{lesson_uuid}")
    if not isinstance(payload, dict):
        raise RuntimeError("Unexpected user lesson response from Boot.dev")
    return payload


def summarize_progress(progress: dict) -> dict:
    """Compute required-lesson counts and the next incomplete lesson."""
    chapters: list[dict] = []
    next_lesson: dict | None = None
    total = 0
    complete = 0

    for chapter in progress.get("chapters") or []:
        if not isinstance(chapter, dict):
            continue
        chapter_total = 0
        chapter_complete = 0
        for lesson in chapter.get("lessons") or []:
            if not isinstance(lesson, dict):
                continue
            if lesson.get("isRequired") is False:
                continue
            chapter_total += 1
            done = (
                lesson.get("isComplete") is True
                and lesson.get("isReset") is not True
            )
            if done:
                chapter_complete += 1
            elif next_lesson is None:
                next_lesson = {
                    "uuid": lesson.get("uuid"),
                    "title": lesson.get("title", ""),
                    "chapterUUID": chapter.get("uuid"),
                    "chapterTitle": chapter.get("title", ""),
                }
        total += chapter_total
        complete += chapter_complete
        chapters.append(
            {
                "uuid": chapter.get("uuid"),
                "title": chapter.get("title", ""),
                "total": chapter_total,
                "complete": chapter_complete,
            }
        )

    percent = (complete / total * 100.0) if total else 0.0
    return {
        "chapters": chapters,
        "total": total,
        "complete": complete,
        "percent": percent,
        "next": next_lesson,
    }
