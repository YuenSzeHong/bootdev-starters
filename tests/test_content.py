"""Tests for lesson file selection and free-lesson notices."""

from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout

from bootdev_starters.content import (
    lesson_files,
    print_free_course_notice,
    print_free_lesson_notice,
)


def code_lesson(*, free: bool, hidden: bool = False) -> dict:
    return {
        "uuid": "lesson",
        "type": "type_code",
        "isFree": free,
        "lessonDataCode": {
            "starterFiles": [
                {"name": "main.py", "content": "print('hi')"},
                {
                    "name": "main_test.py",
                    "content": "def test(): pass",
                    "isHidden": hidden,
                },
            ]
        },
    }


class LessonFilesTests(unittest.TestCase):
    def test_skips_hidden_files_by_default(self) -> None:
        names = [entry["name"] for entry in lesson_files(code_lesson(free=True, hidden=True))]
        self.assertEqual(names, ["main.py"])

    def test_can_include_hidden_files(self) -> None:
        names = [
            entry["name"]
            for entry in lesson_files(code_lesson(free=True, hidden=True), include_hidden=True)
        ]
        self.assertEqual(names, ["main.py", "main_test.py"])


class FreeNoticeTests(unittest.TestCase):
    def render(self, function, *args) -> str:
        output = io.StringIO()
        with redirect_stdout(output):
            function(*args)
        return output.getvalue()

    def test_free_lesson_is_not_blocked(self) -> None:
        self.assertIsNone(print_free_lesson_notice(code_lesson(free=True)))

    def test_free_lesson_prints_a_note(self) -> None:
        text = self.render(print_free_lesson_notice, code_lesson(free=True))
        self.assertIn("this lesson is free", text)

    def test_paid_lesson_has_no_note(self) -> None:
        text = self.render(print_free_lesson_notice, code_lesson(free=False))
        self.assertEqual(text, "")

    def test_all_free_course_prints_a_note(self) -> None:
        lesson = code_lesson(free=True)
        text = self.render(
            print_free_course_notice,
            {"title": "Learn Go", "slug": "learn-golang"},
            [(lesson, "chapter")],
        )
        self.assertIn("Learn Go", text)

    def test_mixed_course_has_no_note(self) -> None:
        text = self.render(
            print_free_course_notice,
            {"title": "Learn Go", "slug": "learn-golang"},
            [(code_lesson(free=True), "one"), (code_lesson(free=False), "two")],
        )
        self.assertEqual(text, "")


if __name__ == "__main__":
    unittest.main()
