"""GitHub checks lessons: collect a repository URL and optionally submit it."""

from __future__ import annotations

import re
import sys

from ..content import lesson_data
from .common import submit_lesson_result


def repository_url(args: object, lesson: dict) -> str:
    """Return the repository URL from a flag, a prompt, or piped stdin."""
    repo = getattr(args, "repo", None) or getattr(args, "input", None)
    if not isinstance(repo, str) or not repo.strip():
        if sys.stdin.isatty():
            data = lesson_data(lesson, "lessonDataGitHubChecks")
            checks = data.get("gitHubChecks", {}).get("steps") or []
            if checks:
                print("This lesson checks a public Git repository:")
                for step in checks:
                    if isinstance(step, dict):
                        label = step.get("description") or step.get("stepType") or ""
                        if label:
                            print(f"  - {label}")
            try:
                repo = input("Git repository URL: ")
            except EOFError as error:
                raise RuntimeError("No repository URL was provided") from error
        else:
            repo = sys.stdin.read()
    repo = repo.strip() if isinstance(repo, str) else ""
    if not repo:
        raise RuntimeError(
            "Pass --repo <public git URL>, or pipe the URL on stdin"
        )
    if not re.match(r"^https?://", repo):
        raise RuntimeError("The repository URL must start with http:// or https://")
    return repo


def run_github(args: object, lesson: dict) -> int:
    data = lesson_data(lesson, "lessonDataGitHubChecks")
    checks = data.get("gitHubChecks", {}).get("steps") or []
    for step in checks:
        if isinstance(step, dict):
            print(f"- {step.get('stepType')}: {step.get('description', '')}".rstrip(": "))

    repo = repository_url(args, lesson)
    print(f"Repository: {repo}")
    if getattr(args, "submit", False):
        return submit_lesson_result(args, lesson, input_text=str(repo))
    print("Run the checks on Boot.dev, or pass --submit to send this URL.")
    return 0
