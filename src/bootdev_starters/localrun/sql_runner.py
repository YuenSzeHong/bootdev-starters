"""Local runner for SQL lessons (executes against the Boot.dev SQL API)."""

from __future__ import annotations

from pathlib import Path

import httpx

from ..config import API_ROOT
from ..content import print_local_progress_notice
from ..submit import collect_code_files
from .common import submit_lesson_result

SQL_API_URL = f"{API_ROOT}/courses_sql_api"


def sql_api(code: str) -> dict:
    try:
        response = httpx.post(SQL_API_URL, json={"code": code}, timeout=60.0)
    except httpx.HTTPError as error:
        raise RuntimeError(f"Could not reach the Boot.dev SQL API: {error}") from error
    if response.status_code >= 400:
        detail = response.text.strip()[:500]
        raise RuntimeError(
            f"Boot.dev SQL API returned HTTP {response.status_code}: {detail}"
        )
    try:
        data = response.json()
    except ValueError as error:
        raise RuntimeError("The Boot.dev SQL API returned non-JSON data") from error
    if not isinstance(data, dict):
        raise RuntimeError("The Boot.dev SQL API returned an unexpected payload")
    return data


def sql_code(lesson: dict, directory: Path) -> str:
    files = collect_code_files(lesson, directory)
    # Starter order in the payload lists the main file first, but numbered
    # files (001_up.sql, 002_main.sql, ...) must execute in name order or
    # the SELECT runs before the CREATE TABLE it depends on.
    sql_files = sorted(
        (file for file in files if str(file.get("name", "")).lower().endswith(".sql")),
        key=lambda file: str(file.get("name", "")),
    )
    if not sql_files:
        raise RuntimeError("No .sql starter files were found")
    return "\n".join(str(file.get("content", "")) for file in sql_files)


def render_sql_table(result: dict) -> None:
    headings = result.get("Headings") or []
    rows = result.get("Rows") or []
    if not isinstance(headings, list) or not isinstance(rows, list) or not headings:
        print("Statement executed; no rows were returned.")
        return
    widths = [len(str(heading)) for heading in headings]
    text_rows: list[list[str]] = []
    for row in rows:
        if not isinstance(row, list):
            continue
        values = [str(value) for value in row]
        text_rows.append(values)
        for index, value in enumerate(values[: len(widths)]):
            widths[index] = max(widths[index], len(value))
    header = " | ".join(
        str(heading).ljust(widths[index]) for index, heading in enumerate(headings)
    )
    print(header)
    print("-+-".join("-" * width for width in widths))
    for values in text_rows:
        print(
            " | ".join(
                value.ljust(widths[index])
                for index, value in enumerate(values[: len(widths)])
            )
        )
    print(f"({len(text_rows)} row{'s' if len(text_rows) != 1 else ''})")


def sql_command(args: object, lesson: dict) -> int:
    directory = Path(getattr(args, "directory", ".")).expanduser().resolve()
    code = sql_code(lesson, directory)
    result = sql_api(code)
    render_sql_table(result)
    if not getattr(args, "submit", False):
        print_local_progress_notice()
        return 0
    return submit_lesson_result(args, lesson, sql_result=result)
