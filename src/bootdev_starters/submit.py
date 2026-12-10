"""Build and send lesson submissions to Boot.dev."""

from __future__ import annotations

import os
from pathlib import Path

from .auth import Session
from .content import lesson_data, lesson_files, safe_file_path


class UnsupportedLesson(RuntimeError):
    """The lesson type needs editor/terminal state that the CLI cannot build."""


class PayloadError(RuntimeError):
    """The local answers cannot be turned into a valid submission."""


def local_timezone() -> str:
    timezone = os.environ.get("TZ")
    if timezone:
        return timezone.lstrip(":")
    try:
        name = Path("/etc/timezone").read_text(encoding="utf-8").strip()
        if name:
            return name
    except OSError:
        pass
    try:
        target = os.path.realpath("/etc/localtime")
    except OSError:
        target = ""
    marker = "/zoneinfo/"
    if marker in target:
        return target.split(marker, 1)[1]
    return "UTC"


def choice_questions(lesson: dict) -> list[dict]:
    data = lesson_data(lesson, "lessonDataMultipleChoice")
    questions = data.get("questions") or []
    if not isinstance(questions, list):
        raise PayloadError("Unexpected multiple-choice data")
    return [question for question in questions if isinstance(question, dict)]


def choice_answer(question: dict, value: str) -> str:
    """Accept a 1-based option number or the exact answer text."""
    options = question.get("answers") or []
    if not isinstance(options, list):
        options = []
    text = value.strip()
    if text.isdigit():
        index = int(text) - 1
        if 0 <= index < len(options):
            return str(options[index])
    if text in options:
        return text
    raise PayloadError(
        f"Answer {value!r} is not one of: {', '.join(str(o) for o in options)}"
    )


def build_choice_answers(lesson: dict, values: list[str]) -> list[str]:
    questions = choice_questions(lesson)
    if len(values) != len(questions):
        raise PayloadError(
            f"Expected {len(questions)} answer(s), got {len(values)}. "
            "Pass one --answer per question."
        )
    return [
        choice_answer(question, value)
        for question, value in zip(questions, values, strict=True)
    ]


def collect_code_files(lesson: dict, directory: Path) -> list[dict]:
    files: list[dict] = []
    # The web editor's file list is a deep clone of the raw starterFiles
    # array (hidden and readonly entries included) and submits it as-is;
    # mirror that exactly. Hidden files are not downloaded locally, so
    # their starter content is used.
    for entry in lesson_files(lesson, include_hidden=True):
        name = entry.get("name")
        if not isinstance(name, str):
            continue
        local = safe_file_path(directory, name)
        if local.is_file():
            content = local.read_text(encoding="utf-8")
        else:
            content = entry.get("content")
            if not isinstance(content, str):
                content = ""
        # Match the web editor's file objects, which carry the hidden /
        # readonly flags alongside name and content.
        files.append(
            {
                "name": name,
                "content": content,
                "isHidden": entry.get("isHidden") is True,
                "isReadonly": entry.get("isReadonly") is True,
            }
        )
    if not files:
        raise PayloadError(
            f"No starter files found in {directory}; run the lesson download first"
        )
    return files


def build_payload(
    lesson: dict,
    *,
    answers: list[str] | None = None,
    input_text: str | None = None,
    directory: Path | None = None,
    shell_results: list[dict] | None = None,
    sql_result: dict | None = None,
) -> dict:
    lesson_type = lesson.get("type")
    answers = answers or []
    directory = directory or Path(".")

    if lesson_type == "type_choice":
        return {"inputs": build_choice_answers(lesson, answers)}

    if lesson_type in {"type_text_input", "type_interview_chat", "type_github_checks"}:
        if input_text is None or not input_text.strip():
            if lesson_type == "type_github_checks":
                raise PayloadError("This lesson needs a git repository URL")
            raise PayloadError("This lesson type needs a text answer")
        return {"input": input_text.strip()}

    if lesson_type in {"type_code", "type_code_tests"}:
        # ``input`` is the captured stdout of the local run (program output
        # for type_code, test-runner output for type_code_tests), mirroring
        # the web editor, which submits the output it collected from its
        # in-browser run. Sending "" fails grading even for correct files.
        payload = {
            "input": input_text or "",
            "files": collect_code_files(lesson, directory),
        }
        if lesson.get("codeLastMod"):
            payload["codeLastModAt"] = lesson["codeLastMod"]
        return payload

    if lesson_type == "type_code_sql":
        if sql_result is None:
            raise PayloadError(
                "SQL submissions need the query result; run the lesson first"
            )
        payload = {
            "files": collect_code_files(lesson, directory),
            "headings": sql_result.get("Headings") or [],
            "rows": sql_result.get("Rows") or [],
        }
        if lesson.get("codeLastMod"):
            payload["codeLastModAt"] = lesson["codeLastMod"]
        return payload

    if lesson_type == "type_shell":
        if not shell_results:
            raise PayloadError(
                "Shell submissions need the results of the lesson commands"
            )
        return {"shellResults": shell_results}

    if lesson_type == "type_cli":
        raise UnsupportedLesson(
            "type_cli lessons must be run or submitted with the official "
            "'bootdev' CLI"
        )
    raise UnsupportedLesson(f"Unsupported lesson type: {lesson_type}")


def submission_body(lesson: dict, payload: dict) -> dict:
    body = dict(payload)
    if lesson.get("lastMod") is not None:
        body["contentLastMod"] = lesson["lastMod"]
    body["userTimezone"] = local_timezone()
    return body


def submit_lesson(session: Session, lesson: dict, body: dict) -> dict:
    lesson_uuid = lesson.get("uuid")
    if not lesson_uuid:
        raise RuntimeError("Lesson is missing a UUID")
    response = session.request(
        "POST",
        f"/v1/lessons/{lesson_uuid}/",
        json_body=body,
        timeout=120.0,
    )
    if not isinstance(response, dict):
        raise RuntimeError("Unexpected submission response from Boot.dev")
    return response


def describe_event(event: dict) -> str:
    slug = event.get("resultSlug") or "unknown"
    message = event.get("resultMessage")
    reward = event.get("xpReward")
    parts = [f"Result: {slug}"]
    if isinstance(message, str) and message:
        parts.append(message)
    if isinstance(reward, (int, float)) and reward:
        parts.append(f"+{reward} XP")
    return " — ".join(parts)
