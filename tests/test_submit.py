"""Tests for submission payload construction."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bootdev_starters.submit import (
    PayloadError,
    UnsupportedLesson,
    build_payload,
    submission_body,
)


def choice_lesson() -> dict:
    return {
        "uuid": "lesson",
        "type": "type_choice",
        "lastMod": "2026-01-01T00:00:00Z",
        "lessonDataMultipleChoice": {
            "questions": [
                {"question": "q1", "answers": ["a", "b"], "answer": "b"},
                {"question": "q2", "answers": ["c", "d"], "answer": "d"},
            ]
        },
    }


class ChoiceTests(unittest.TestCase):
    def test_accepts_indexes_and_exact_text(self) -> None:
        payload = build_payload(choice_lesson(), answers=["2", "d"])
        self.assertEqual(payload, {"inputs": ["b", "d"]})

    def test_rejects_wrong_answer_count(self) -> None:
        with self.assertRaises(PayloadError):
            build_payload(choice_lesson(), answers=["2"])

    def test_rejects_unknown_answer(self) -> None:
        with self.assertRaises(PayloadError):
            build_payload(choice_lesson(), answers=["z", "d"])


class TextTests(unittest.TestCase):
    def test_text_payload(self) -> None:
        lesson = {"type": "type_text_input", "lastMod": "2026-01-01T00:00:00Z"}
        self.assertEqual(
            build_payload(lesson, input_text="hello"), {"input": "hello"}
        )

    def test_text_needs_an_answer(self) -> None:
        lesson = {"type": "type_text_input"}
        with self.assertRaises(PayloadError):
            build_payload(lesson)


class CodeTests(unittest.TestCase):
    def lesson(self) -> dict:
        return {
            "uuid": "lesson",
            "type": "type_code",
            "lastMod": "2026-01-01T00:00:00Z",
            "codeLastMod": "2026-02-02T00:00:00Z",
            "lessonDataCode": {
                "starterFiles": [{"name": "main.py", "content": "starter"}]
            },
        }

    def test_uses_starter_content_when_local_file_is_missing(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            payload = build_payload(
                self.lesson(),
                input_text="",
                directory=Path(temporary),
            )
        self.assertEqual(
            payload["files"],
            [
                {
                    "name": "main.py",
                    "content": "starter",
                    "isHidden": False,
                    "isReadonly": False,
                }
            ],
        )
        self.assertEqual(payload["codeLastModAt"], "2026-02-02T00:00:00Z")

    def test_prefers_local_file_content(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "main.py").write_text("local", encoding="utf-8")
            payload = build_payload(
                self.lesson(), input_text="out", directory=root
            )
        self.assertEqual(
            payload["files"],
            [
                {
                    "name": "main.py",
                    "content": "local",
                    "isHidden": False,
                    "isReadonly": False,
                }
            ],
        )
        self.assertEqual(payload["input"], "out")

    def test_payload_includes_all_files_with_flags(self) -> None:
        # Mirrors the web editor submission: every file is sent as a full
        # editor object (name/content/isHidden/isReadonly), including
        # readonly test harness files.
        lesson = self.lesson()
        lesson["type"] = "type_code_tests"
        lesson["lessonDataCode"]["starterFiles"] = [
            {"name": "main.py", "content": "local"},
            {"name": "main_test.py", "content": "tests", "isReadonly": True},
        ]
        with tempfile.TemporaryDirectory() as temporary:
            payload = build_payload(
                lesson, input_text="test output", directory=Path(temporary)
            )
        self.assertEqual(payload["input"], "test output")
        self.assertEqual(
            payload["files"],
            [
                {
                    "name": "main.py",
                    "content": "local",
                    "isHidden": False,
                    "isReadonly": False,
                },
                {
                    "name": "main_test.py",
                    "content": "tests",
                    "isHidden": False,
                    "isReadonly": True,
                },
            ],
        )

    def test_payload_includes_hidden_files(self) -> None:
        # The web editor clones the raw starterFiles array (hidden entries
        # included, e.g. unit_test.ts) and submits it unchanged.
        lesson = self.lesson()
        lesson["lessonDataCode"]["starterFiles"] = [
            {"name": "main.py", "content": "local"},
            {
                "name": "unit_test.py",
                "content": "harness",
                "isHidden": True,
                "isReadonly": True,
            },
        ]
        with tempfile.TemporaryDirectory() as temporary:
            payload = build_payload(
                lesson, input_text="", directory=Path(temporary)
            )
        self.assertEqual(
            [file["name"] for file in payload["files"]],
            ["main.py", "unit_test.py"],
        )
        self.assertTrue(payload["files"][1]["isHidden"])

    def test_rejects_unsafe_starter_paths(self) -> None:
        lesson = self.lesson()
        lesson["lessonDataCode"]["starterFiles"] = [
            {"name": "../escape.py", "content": "x"}
        ]
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(RuntimeError):
                build_payload(lesson, directory=Path(temporary))


class ShellTests(unittest.TestCase):
    def results(self) -> list[dict]:
        return [
            {
                "command": "echo hi",
                "commandExists": True,
                "exitCode": 0,
                "stdout": "hi\n",
                "stderr": "",
            }
        ]

    def test_shell_payload(self) -> None:
        self.assertEqual(
            build_payload({"type": "type_shell"}, shell_results=self.results()),
            {"shellResults": self.results()},
        )

    def test_shell_needs_results(self) -> None:
        with self.assertRaises(PayloadError):
            build_payload({"type": "type_shell"})


class SQLTests(unittest.TestCase):
    def lesson(self) -> dict:
        return {
            "uuid": "lesson",
            "type": "type_code_sql",
            "codeLastMod": "2026-02-02T00:00:00Z",
            "lessonDataCodeSQL": {
                "starterFiles": [{"name": "001_main.sql", "content": "SELECT 1;"}]
            },
        }

    def result(self) -> dict:
        return {"Headings": ["x"], "Rows": [["1"]]}

    def test_sql_payload_uses_query_result(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            payload = build_payload(
                self.lesson(),
                directory=Path(temporary),
                sql_result=self.result(),
            )
        self.assertEqual(payload["headings"], ["x"])
        self.assertEqual(payload["rows"], [["1"]])
        self.assertEqual(
            payload["files"],
            [
                {
                    "name": "001_main.sql",
                    "content": "SELECT 1;",
                    "isHidden": False,
                    "isReadonly": False,
                }
            ],
        )
        self.assertEqual(payload["codeLastModAt"], "2026-02-02T00:00:00Z")

    def test_sql_needs_a_query_result(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(PayloadError):
                build_payload(self.lesson(), directory=Path(temporary))


class GitHubTests(unittest.TestCase):
    def test_github_payload_is_the_repository_url(self) -> None:
        self.assertEqual(
            build_payload(
                {"type": "type_github_checks"},
                input_text=" https://github.com/boots/code ",
            ),
            {"input": "https://github.com/boots/code"},
        )

    def test_github_needs_a_repository_url(self) -> None:
        with self.assertRaises(PayloadError):
            build_payload({"type": "type_github_checks"})


class CliTests(unittest.TestCase):
    def test_cli_lesson_still_needs_the_official_cli(self) -> None:
        with self.assertRaises(UnsupportedLesson):
            build_payload({"type": "type_cli"})


class SubmissionBodyTests(unittest.TestCase):
    def test_injects_content_mod_and_timezone(self) -> None:
        lesson = {"lastMod": "2026-01-01T00:00:00Z"}
        with patch.dict(os.environ, {"TZ": "Asia/Tokyo"}):
            body = submission_body(lesson, {"input": "x"})
        self.assertEqual(body["contentLastMod"], "2026-01-01T00:00:00Z")
        self.assertEqual(body["userTimezone"], "Asia/Tokyo")
        self.assertEqual(body["input"], "x")


if __name__ == "__main__":
    unittest.main()
