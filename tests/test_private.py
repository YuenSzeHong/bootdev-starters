"""Tests for progress summarization."""

from __future__ import annotations

import unittest

from bootdev_starters.private import summarize_progress


class ProgressSummaryTests(unittest.TestCase):
    def test_counts_required_lessons_and_finds_next(self) -> None:
        progress = {
            "courseUUID": "course",
            "chapters": [
                {
                    "uuid": "c1",
                    "title": "One",
                    "lessons": [
                        {
                            "uuid": "l1",
                            "title": "A",
                            "isRequired": True,
                            "isComplete": True,
                            "isReset": False,
                        },
                        {
                            "uuid": "l2",
                            "title": "B",
                            "isRequired": True,
                            "isComplete": True,
                            "isReset": True,
                        },
                        {
                            "uuid": "l3",
                            "title": "Optional",
                            "isRequired": False,
                            "isComplete": False,
                            "isReset": False,
                        },
                    ],
                }
            ],
        }
        summary = summarize_progress(progress)
        self.assertEqual(summary["total"], 2)
        self.assertEqual(summary["complete"], 1)
        self.assertEqual(summary["percent"], 50.0)
        self.assertEqual(summary["next"]["uuid"], "l2")

    def test_empty_progress(self) -> None:
        summary = summarize_progress({})
        self.assertEqual(summary["total"], 0)
        self.assertEqual(summary["complete"], 0)
        self.assertEqual(summary["percent"], 0.0)
        self.assertIsNone(summary["next"])


if __name__ == "__main__":
    unittest.main()
