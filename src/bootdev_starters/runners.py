"""Interactive lesson runners: shell, choice, text, interview."""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from .api import lesson_payload
from .auth import Session
from .content import (
    lesson_data,
    print_free_lesson_notice,
    print_local_progress_notice,
)
from .http import post_json
from .submit import (
    build_payload,
    describe_event,
    submission_body,
    submit_lesson,
)


def run_shell_lesson(
    directory: Path,
    commands: list[str],
    image: str,
    runtime: str,
    install_wsl: bool = False,
) -> None:
    command = "\n".join(commands)
    if runtime == "auto":
        # Share the submission path's resolution order (native Linux first)
        # so interactive and --submit runs pick the same environment.
        from .localrun.shell_runner import detect_shell_runtime

        detected = detect_shell_runtime("auto")
        if detected is not None:
            runtime = detected
        elif os.name == "nt":
            if install_wsl or input(
                "No Linux runtime was found. Install WSL2 now with "
                "'wsl --install'? [y/N] "
            ).strip().lower() in {"y", "yes"}:
                subprocess.run(["wsl.exe", "--install"], check=True)
                raise RuntimeError(
                    "WSL2 installation was started. Restart Windows if requested, "
                    "then rerun this lesson with --runtime wsl."
                )
            raise RuntimeError(
                "A Linux runtime is required. Install WSL2 with 'wsl --install', "
                "or rerun after installing Docker or Podman."
            )
        else:
            raise RuntimeError(
                "No supported Linux runtime found. Install Docker or Podman; "
                "Linux users can use --runtime native, and Windows users can "
                "install WSL2."
            )

    if runtime == "native":
        if not sys.platform.startswith("linux"):
            raise RuntimeError("--runtime native is only supported on Linux")
        subprocess.run(["bash", "-lc", command], cwd=directory, check=True)
        return

    if runtime in {"docker", "podman"}:
        if not shutil.which(runtime):
            raise RuntimeError(f"{runtime} is not installed or not on PATH")
        runtime_args = [
            runtime,
            "run",
            "--rm",
            "--mount",
            f"type=bind,src={directory},dst=/home/user",
            "--workdir",
            "/home/user",
            image,
        ]
        subprocess.run(runtime_args + ["bash", "-lc", command], check=True)
        return

    if runtime == "wsl":
        if not shutil.which("wsl.exe"):
            raise RuntimeError("WSL2 is required on Windows; install it with: wsl --install")
        wsl_directory = subprocess.run(
            ["wsl.exe", "wslpath", "-a", str(directory)],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        subprocess.run(
            ["wsl.exe", "--cd", wsl_directory, "--", "bash", "-lc", command],
            check=True,
        )
        return

    raise RuntimeError(f"Unsupported Linux runtime: {runtime}")


def print_task_type_notice(lesson: dict, lesson_ref: str | None = None) -> None:
    task_type = lesson.get("type")
    if task_type == "type_cli":
        print(
            "This lesson runs checks through the official Boot.dev CLI. "
            "Run it with: bootdev run <lesson> or submit with: "
            "bootdev-starters submit <lesson>"
        )
        return
    if task_type == "type_github_checks":
        reference = lesson_ref or lesson.get("uuid") or lesson.get("slug")
        print(
            "This lesson checks a GitHub repository. Run it with: "
            f"bootdev-starters run {reference} "
            "(it will ask for the repository URL), or pass --repo <url>."
        )
        return
    if task_type in {"type_code", "type_code_tests", "type_code_sql"}:
        print(
            "This is a code lesson. Run it locally with: "
            f"bootdev-starters run {lesson_ref or lesson.get('uuid')}"
        )
        return

    command_by_type = {
        "type_choice": "choice",
        "type_text_input": "text",
        "type_shell": "shell",
        "type_interview_chat": "interview",
    }
    command = command_by_type.get(task_type)
    if command and isinstance(task_type, str):
        reference = lesson_ref or lesson.get("uuid") or lesson.get("slug")
        print(
            f"This is a {task_type.removeprefix('type_').replace('_', ' ')} lesson. "
            f"Run it locally with: bootdev-starters {command} {reference}"
        )


def maybe_run_lesson(lesson: dict, lesson_ref: str, force: bool = False) -> None:
    command_by_type = {
        "type_choice": "choice",
        "type_text_input": "text",
        "type_shell": "shell",
        "type_interview_chat": "interview",
        "type_github_checks": "run",
        "type_code": "run",
        "type_code_tests": "run",
        "type_code_sql": "run",
    }
    command = command_by_type.get(lesson.get("type"))
    if not command:
        return

    suggestion = f"bootdev-starters {command} {lesson_ref}"
    if not force:
        interactive_terminal = sys.stdin.isatty() and (
            sys.stdout.isatty() or sys.stderr.isatty()
        )
        if not interactive_terminal:
            return
        print(
            f"Run this lesson now? [{suggestion}] [y/N] ",
            end="",
            file=sys.stderr,
            flush=True,
        )
        answer = input().strip().lower()
        if answer not in {"y", "yes"}:
            return

    interactive_output = None if sys.stdout.isatty() else sys.stderr
    env = os.environ.copy()
    source_root = str(Path(__file__).resolve().parents[1])
    env["PYTHONPATH"] = source_root + os.pathsep + env.get("PYTHONPATH", "")
    subprocess.run(
        [sys.executable, "-m", "bootdev_starters.cli", command, lesson_ref],
        check=True,
        stdout=interactive_output,
        env=env,
    )


def maybe_submit(
    args: argparse.Namespace,
    lesson: dict,
    *,
    answers: list[str] | None = None,
    input_text: str | None = None,
) -> bool:
    """Submit when logged in, either on request or after a local run.

    Returns True when a submission was actually sent, so callers can avoid
    printing the "local work was not submitted" notice.
    """
    explicit = bool(getattr(args, "submit", False))
    if getattr(args, "no_submit", False):
        if explicit:
            raise RuntimeError("Submitting is disabled by --no-submit.")
        return False
    if not explicit:
        interactive = sys.stdin.isatty() and (
            sys.stdout.isatty() or sys.stderr.isatty()
        )
        if not interactive:
            return False
    session = Session.open(
        getattr(args, "config", None),
        anonymous=getattr(args, "anonymous", False),
    )
    if session is None:
        if explicit:
            raise RuntimeError(
                "Submitting requires a login; remove --anonymous or run "
                "'bootdev-starters login'."
            )
        return False
    try:
        if not explicit:
            print(
                "Submit this lesson to Boot.dev? [y/N] ",
                end="",
                file=sys.stderr,
                flush=True,
            )
            if input().strip().lower() not in {"y", "yes"}:
                return False
        payload = build_payload(lesson, answers=answers, input_text=input_text)
        event = submit_lesson(session, lesson, submission_body(lesson, payload))
        if event.get("resultSlug") in {"failure", "system-error"}:
            raise RuntimeError(describe_event(event))
        print(describe_event(event))
        return True
    finally:
        session.close()


def command_choice(args: argparse.Namespace) -> int:
    lesson = lesson_payload(args.lesson)
    print_free_lesson_notice(lesson)
    data = lesson_data(lesson, "lessonDataMultipleChoice")
    questions = data.get("questions") or []
    score = 0
    selected_answers: list[str] = []
    for number, question in enumerate(questions, 1):
        print(f"\n{number}. {question['question']}")
        for option_number, answer in enumerate(question.get("answers") or [], 1):
            print(f"  {option_number}. {answer}")
        selected = input("Answer: ").strip()
        try:
            answer = question["answers"][int(selected) - 1]
        except (ValueError, IndexError):
            answer = ""
        selected_answers.append(answer)
        if answer == question.get("answer"):
            print("Correct")
            score += 1
        else:
            print(f"Incorrect. Expected: {question.get('answer')}")
    print(f"Score: {score}/{len(questions)}")
    submitted = False
    if all(selected_answers) and len(selected_answers) == len(questions):
        submitted = maybe_submit(args, lesson, answers=selected_answers)
    if not submitted:
        print_local_progress_notice()
    return 0


def command_text(args: argparse.Namespace) -> int:
    lesson = lesson_payload(args.lesson)
    print_free_lesson_notice(lesson)
    data = lesson_data(lesson, "lessonDataTextInput")
    print(data.get("readme", ""))
    response = input("\nResponse: ")
    if not maybe_submit(args, lesson, input_text=response):
        print_local_progress_notice()
    return 0


def command_shell(args: argparse.Namespace) -> int:
    lesson = lesson_payload(args.lesson)
    print_free_lesson_notice(lesson)
    data = lesson_data(lesson, "lessonDataShell")
    shell_data = data.get("shellData")
    if shell_data is None:
        shell_data = {}
    if not isinstance(shell_data, dict):
        raise RuntimeError("Unsupported shellData format")
    directory = Path(args.directory).expanduser().resolve()
    directory.mkdir(parents=True, exist_ok=True)
    print(data.get("readme", ""))
    print(f"\nLocal shell directory: {directory}")

    init_commands = []
    if args.run_init:
        init_commands = shell_data.get("initCommands") or []
        if isinstance(init_commands, str):
            init_commands = [init_commands]
        if not isinstance(init_commands, list) or not all(isinstance(command, str) for command in init_commands):
            raise RuntimeError("Unsupported shell initCommands format")
    container_command = []
    if init_commands:
        container_command.extend(init_commands)
    commands = args.command or []
    if isinstance(commands, str):
        commands = [commands]
    if commands:
        container_command.extend(commands)
    if args.submit:
        from .localrun import submit_shell_lesson

        return submit_shell_lesson(args, lesson)
    if commands:
        run_shell_lesson(
            directory, container_command, args.image, args.runtime, args.install_wsl
        )
    else:
        if container_command:
            container_command.append("exec bash -i")
        else:
            container_command = ["exec bash -i"]
        run_shell_lesson(
            directory, container_command, args.image, args.runtime, args.install_wsl
        )
    print_local_progress_notice()
    return 0


def run_llm(messages: list[dict[str, str]], args: argparse.Namespace) -> str | None:
    provider = args.llm_provider
    if provider == "auto":
        if args.llm_command:
            provider = "command"
        elif os.getenv("OPENAI_API_KEY"):
            provider = "openai"
        elif os.getenv("ANTHROPIC_API_KEY"):
            provider = "anthropic"
        else:
            return None

    if provider == "command":
        if not args.llm_command:
            raise RuntimeError("--llm-provider command requires --llm-command")
        prompt = "\n\n".join(
            f"{message['role'].capitalize()}:\n{message['content']}"
            for message in messages
        )
        try:
            result = subprocess.run(
                shlex.split(args.llm_command),
                input=prompt,
                text=True,
                capture_output=True,
                check=False,
            )
        except OSError as error:
            raise RuntimeError(f"Could not run LLM command: {error}") from error
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or "LLM command failed")
        return result.stdout

    if provider == "openai":
        api_key = os.getenv("OPENAI_API_KEY")
        base_url = args.llm_base_url or os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
        local_base_url = base_url.startswith(("http://localhost", "http://127.0.0.1", "http://[::1]"))
        if not api_key and not local_base_url:
            raise RuntimeError("OPENAI_API_KEY is required for remote OpenAI-compatible providers")
        payload = {
            "model": args.llm_model or "gpt-4o-mini",
            "messages": messages,
        }
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        result = post_json(
            base_url.rstrip("/") + "/chat/completions",
            payload,
            headers,
        )
        try:
            return result["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as error:
            raise RuntimeError("Unexpected OpenAI-compatible response") from error

    if provider == "anthropic":
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is required for the anthropic provider")
        base_url = args.llm_base_url or "https://api.anthropic.com/v1"
        payload = {
            "model": args.llm_model or "claude-3-5-sonnet-latest",
            "max_tokens": 800,
            "messages": [message for message in messages if message["role"] != "system"],
        }
        system_message = next(
            (message["content"] for message in messages if message["role"] == "system"),
            None,
        )
        if system_message:
            payload["system"] = system_message
        result = post_json(
            base_url.rstrip("/") + "/messages",
            payload,
            {
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
            },
        )
        try:
            return result["content"][0]["text"]
        except (KeyError, IndexError, TypeError) as error:
            raise RuntimeError("Unexpected Anthropic response") from error

    if provider == "ollama":
        base_url = args.llm_base_url or "http://localhost:11434"
        result = post_json(
            base_url.rstrip("/") + "/api/chat",
            {
                "model": args.llm_model or "llama3.2",
                "messages": messages,
                "stream": False,
            },
            {},
        )
        try:
            return result["message"]["content"]
        except (KeyError, TypeError) as error:
            raise RuntimeError("Unexpected Ollama response") from error

    raise RuntimeError(f"Unsupported LLM provider: {provider}")


def command_interview(args: argparse.Namespace) -> int:
    lesson = lesson_payload(args.lesson)
    print_free_lesson_notice(lesson)
    data = lesson_data(lesson, "lessonDataInterviewChat")
    student_prompt = data.get("studentPrompt", "")
    acceptance_criteria = data.get("acceptanceCriteria") or ""
    print(student_prompt)
    if not args.llm_command and args.llm_provider == "auto" and not (
        os.getenv("OPENAI_API_KEY") or os.getenv("ANTHROPIC_API_KEY")
    ):
        print("No LLM configured; response was not submitted to Boot.dev.")
        return 0

    system_prompt = (
        "Act as a supportive technical interviewer. Continue this interview. "
        "Evaluate the latest response. If it fully satisfies the prompt and "
        "acceptance criteria, end your response with the exact marker "
        "<INTERVIEW_COMPLETE> on its own line. Otherwise ask one useful "
        "follow-up question and do not use that marker. Keep feedback concise."
    )
    if acceptance_criteria:
        system_prompt += f"\n\nAcceptance criteria:\n{acceptance_criteria}"
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": student_prompt},
    ]
    turn = 1
    while True:
        response = input(f"\nYour response ({turn}, /quit to stop): ")
        if response.strip().lower() == "/quit":
            print("Interview stopped by user.")
            return 0
        messages.append({"role": "user", "content": response})
        feedback = run_llm(messages, args)
        feedback = feedback or "No feedback returned."
        complete = "<INTERVIEW_COMPLETE>" in feedback
        feedback = feedback.replace("<INTERVIEW_COMPLETE>", "").rstrip()
        print("\nLLM feedback:\n" + feedback)
        if complete:
            print("\nInterview complete.")
            print_local_progress_notice()
            return 0
        messages.append({"role": "assistant", "content": feedback})
        turn += 1
