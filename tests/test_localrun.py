"""Tests for local runners shared with the run and shell commands."""

from __future__ import annotations

import argparse
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bootdev_starters.localrun import (
    command_matches,
    match_shell_checks,
    output_matches,
    repository_url,
)
from bootdev_starters.localrun.sql_runner import sql_code


def github_lesson() -> dict:
    return {
        "uuid": "lesson",
        "type": "type_github_checks",
        "lessonDataGitHubChecks": {"gitHubChecks": {"steps": []}},
    }


class RepositoryUrlTests(unittest.TestCase):
    def args(self, repo: str | None = None, text: str | None = None):
        return argparse.Namespace(repo=repo, input=text)

    def test_prefers_repo_flag(self) -> None:
        self.assertEqual(
            repository_url(self.args(repo="https://github.com/a/b"), github_lesson()),
            "https://github.com/a/b",
        )

    def test_accepts_input_alias(self) -> None:
        self.assertEqual(
            repository_url(self.args(text="https://github.com/a/b"), github_lesson()),
            "https://github.com/a/b",
        )

    def test_reads_piped_stdin(self) -> None:
        with patch("sys.stdin", io.StringIO("https://github.com/a/b\n")):
            self.assertEqual(
                repository_url(self.args(), github_lesson()),
                "https://github.com/a/b",
            )

    def test_prompts_when_interactive(self) -> None:
        class Terminal(io.StringIO):
            def isatty(self) -> bool:
                return True

        with (
            patch("sys.stdin", Terminal()),
            patch("builtins.input", return_value="https://github.com/a/b"),
        ):
            self.assertEqual(
                repository_url(self.args(), github_lesson()),
                "https://github.com/a/b",
            )

    def test_rejects_non_http_urls(self) -> None:
        with self.assertRaises(RuntimeError):
            repository_url(self.args(repo="git@github.com:a/b.git"), github_lesson())

    def test_reports_missing_url(self) -> None:
        with patch("sys.stdin", io.StringIO("")):
            with self.assertRaises(RuntimeError):
                repository_url(self.args(), github_lesson())


class SqlCodeTests(unittest.TestCase):
    def test_executes_numbered_files_in_name_order(self) -> None:
        # Payload starter order lists 002_main.sql before 001_up.sql; the
        # SELECT must still run after the CREATE TABLE.
        lesson = {
            "type": "type_code_sql",
            "lessonDataCodeSQL": {
                "progLang": "sql",
                "starterFiles": [
                    {"name": "002_main.sql", "content": "SELECT age FROM users;"},
                    {
                        "name": "001_up.sql",
                        "content": "CREATE TABLE users (age INTEGER);",
                    },
                ],
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "002_main.sql").write_text(
                "SELECT age FROM users;", encoding="utf-8"
            )
            (directory / "001_up.sql").write_text(
                "CREATE TABLE users (age INTEGER);", encoding="utf-8"
            )
            code = sql_code(lesson, directory)
        self.assertLess(code.index("CREATE TABLE"), code.index("SELECT"))


class OutputTests(unittest.TestCase):
    def test_ignores_trailing_newlines(self) -> None:
        self.assertTrue(output_matches("hello\n", "hello"))

    def test_detects_different_output(self) -> None:
        self.assertFalse(output_matches("hello\n", "bye\n"))


class ShellMatchTests(unittest.TestCase):
    def test_last_contains(self) -> None:
        match = {"lastContains": ["grep", "--help"]}
        self.assertTrue(command_matches("grep --help", match))
        self.assertFalse(command_matches("grep --version", match))

    def test_command_contains_all_and_none(self) -> None:
        match = {"commandContainsAll": ["echo", "hi"], "commandContainsNone": ["bye"]}
        self.assertTrue(command_matches("echo hi", match))
        self.assertFalse(command_matches("echo bye hi", match))

    def test_picks_the_last_matching_command(self) -> None:
        commands = ["echo first", "echo second", "echo third"]
        results = [{"command": command} for command in commands]
        selected = match_shell_checks(
            [{"matchCommand": {"lastContains": ["echo"]}}],
            commands,
            results,
        )
        self.assertEqual(selected, [{"command": "echo third"}])

    def test_one_result_per_check(self) -> None:
        commands = ["grep --help", "echo hi"]
        results = [{"command": command} for command in commands]
        selected = match_shell_checks(
            [
                {"matchCommand": {"lastContains": ["grep", "--help"]}},
                {"matchCommand": {"lastContains": ["echo"]}},
            ],
            commands,
            results,
        )
        self.assertEqual(
            selected,
            [{"command": "grep --help"}, {"command": "echo hi"}],
        )

    def test_reports_a_missing_command(self) -> None:
        with self.assertRaises(RuntimeError):
            match_shell_checks(
                [{"matchCommand": {"lastContains": ["grep"]}}],
                ["echo hi"],
                [{"command": "echo hi"}],
            )


if __name__ == "__main__":
    unittest.main()
