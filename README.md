# bootdev-starters

**English** | [简体中文](README.zh-CN.md)

An unofficial [Boot.dev](https://www.boot.dev) command-line client: browse courses, download starter files (solutions excluded), and run lessons locally.

In **anonymous mode** it only uses public endpoints, so you can browse courses, download starter files, and practice locally. After **logging in** you can also read your course progress and submit completed lessons to Boot.dev. Credentials are shared with the official CLI through the same config file, but the official CLI does not need to be installed.

> This project is not affiliated with Boot.dev. Please comply with Boot.dev's terms of service; downloaded content is for personal learning only.

## Installation

Requires Python 3.11+. Python 3.11 is the lowest version covering the syntax and standard library used by this project; development uses 3.12. The code does not rely on 3.12+-only features, which keeps compatibility with older systems.

**Option 1: PyPI (recommended)**

```bash
uv tool install bootdev-starters
# or
pip install bootdev-starters
bootdev-starters --help
```

**Option 2: uv (from the repository)**

```bash
git clone https://github.com/YuenSzeHong/bootdev-starters.git
cd bootdev-starters
uv tool install .
bootdev-starters --help
```

For development you can also run directly from the repository without installing:

```bash
uv sync
uv run bootdev-starters --help
```

**Option 3: pip / pipx (from the repository)**

```bash
pip install .
# or
pipx install .
```

**Option 4: run from the repository without installing**

```bash
./bootdev-starters --help
```

## Quick start

```bash
# 0. Optional: log in (downloading and local practice work without login)
bootdev-starters login

# 1. Find a course
bootdev-starters courses python

# 2. Create a study directory and download the first lesson
mkdir my-course && cd my-course
bootdev-starters init learn-memory-management-c

# 3. Download the next lesson
bootdev-starters next

# 4. For a multiple-choice lesson, answer locally; --submit also submits
bootdev-starters choice <lesson-uuid> --submit

# 5. Code lessons: check the environment first, then run locally; --submit submits after passing
bootdev-starters doctor <lesson-uuid> --directory .
bootdev-starters run <lesson-uuid> --directory . --submit

# 6. Check your progress on Boot.dev
bootdev-starters progress
```

`init`, `next`, `prev`, and `refetch` write `.bootdev-current` in the current directory, and later commands detect the course and current lesson automatically.

## Course and lesson identifiers

Most commands accept any of the following forms:

| Type | Example |
|---|---|
| UUID | `8926592f-99b6-4398-a02f-f52e20677f64` |
| slug | `learn-memory-management-c` |
| URL | `https://www.boot.dev/courses/learn-memory-management-c` |
| Lesson URL | `https://www.boot.dev/lessons/<lesson-uuid>` |

When the course argument is omitted, the default is **Learn Memory Management in C** (`learn-memory-management-c`).

## Global options

Global options must come **before** the subcommand:

```bash
bootdev-starters --anonymous progress
bootdev-starters --config ./test-config.yaml status
```

| Option | Description |
|---|---|
| `--config PATH` | Use a specific config file; takes precedence over `BOOTDEV_CONFIG` and default paths |
| `--anonymous` | Ignore saved credentials; all requests use anonymous public endpoints |
| `--no-submit` | Forbid all submissions; `choice`/`text` `--submit` and the `submit` command are rejected |

`--no-submit` is useful when you only want to practice locally and worry about accidentally writing progress. `submit --dry-run` is not affected by it.

## Command reference

### `login` — log in

```bash
bootdev-starters login            # paste the login code interactively
bootdev-starters login <code>     # pass the login code directly (for scripts)
```

1. Open the URL shown in the terminal prompt (default <https://boot.dev/cli/login>) and sign in with your Boot.dev account.
2. The page shows a one-time login code; copy it and paste it into the terminal.
3. On success, the access token, refresh token, and refresh timestamp are written to the config file.

The login code is only used to exchange for tokens; your password never passes through this client. The credentials file has `0600` permissions and is the same YAML file the official CLI uses.

### `logout` — log out

```bash
bootdev-starters logout
```

Best-effort calls the server logout endpoint, then clears the local `access_token`, `refresh_token`, and `last_refresh`. Local credentials are cleared even if the network is unavailable.

### `status` — show login status

```bash
bootdev-starters status
bootdev-starters status --json
```

Shows the current mode (`authenticated` / `anonymous`), the config file path, and your account handle. When the token has expired, it prompts you to log in again.

### `progress` — course progress

```bash
bootdev-starters progress                    # current course
bootdev-starters progress <course>           # a specific course
bootdev-starters progress --json             # raw progress JSON
bootdev-starters progress --feed --limit 10  # recent completions
```

Output includes the number and percentage of completed required lessons, the next incomplete lesson, and per-chapter completion. `--feed` shows user, course, and event UUIDs for recent completions.

Only `isRequired` lessons count toward progress; a lesson counts as complete when `isComplete` is true and it has not been reset (`isReset` is false).

### `submit` — submit a lesson

```bash
bootdev-starters submit [lesson] [options]
```

When `lesson` is omitted, the current directory's `.bootdev-current` or local-file matching is used.

| Option | Description |
|---|---|
| `-a, --answer VALUE` | Multiple-choice answer, repeatable; accepts an option number (`2`) or the full answer text |
| `--input TEXT` | Answer for text/interview lessons; extra input for code lessons |
| `--input-file FILE` | Read the answer from a file |
| `--directory DIR` | Directory to read code-lesson files from, default `.` |
| `--repo URL` / `--input URL` | Repository URL for GitHub checks lessons; prompts interactively or reads stdin when omitted |
| `--command CMD` | Command to run for shell lessons, repeatable |
| `--image IMAGE` | Container image for shell lessons, default `ubuntu:24.04` |
| `--runtime` | Shell runtime: `auto` / `native` / `docker` / `podman` / `wsl` |
| `--dry-run` | Print the JSON that would be sent without making a request; no login required |

Examples:

```bash
# Multiple choice: pass answers in question order
bootdev-starters submit <lesson> -a 2 -a "for loop"

# Text lesson: pass the answer directly, or read it from stdin
bootdev-starters submit <lesson> --input "A mutex guards shared state."

# Code lesson: read starter files from the current directory
bootdev-starters submit <lesson> --directory .

# Inspect the request body first
bootdev-starters submit <lesson> -a 1 --dry-run
```

Supported lesson types:

- `type_choice`: submits `{"inputs": [...]}`.
- `type_text_input` / `type_interview_chat`: submits `{"input": "..."}`.
- `type_code` / `type_code_tests`: submits the files with `input` set to the captured local run output, plus `codeLastModAt`.
- `type_shell`: turns `--command` results into `{"shellResults": [...]}`.
- `type_code_sql`: runs the local SQL, then submits `{"files", "headings", "rows", "codeLastModAt"}`.
- `type_github_checks`: submits `{"input": "<repo URL>"}`; the server performs the repository checks.
- `type_cli`: bridges to the official CLI, running `bootdev submit <lesson-uuid>`; prints installation instructions when the official CLI is not installed.

Code lessons only submit the starter files defined by the lesson: files are read by name from `--directory`, falling back to starter content when missing. Extra files you create are not scanned or submitted.

A successful submission returns `resultSlug: success`; `failure` or `system-error` exits with code `1`. `noop` means the server recorded no new completion (for example a duplicate submission).

### `courses` — list courses

```bash
bootdev-starters courses            # all courses
bootdev-starters courses python     # filter by slug/title
```

Output has three columns: `slug`, `uuid`, `title`.

### `list` — list lessons

```bash
bootdev-starters list [course]
```

Output shows `chapter/lesson-slug`, lesson UUID, and title. You can copy the UUID to download a single lesson.

### `lesson` — download one lesson's starter files

```bash
bootdev-starters lesson <lesson> [-o DIR] [--force] [--include-readme] [--run]
```

| Argument | Description |
|---|---|
| `-o, --output DIR` | Output directory, default `starter-files/<lesson-slug>` |
| `--force` | Overwrite existing files |
| `--include-readme` | Also write `README.md` (the assignment) and download mp4 files it references |
| `--run` | Run the supported lesson type right after downloading, without prompting |

Free lessons can also be downloaded, run locally, and submitted; whether a lesson is free only affects whether Boot.dev allows recording progress, and the client never blocks on it.

### `course` — download a whole course

```bash
bootdev-starters course [course] [-o DIR] [--force] [--include-readme]
```

Directory layout:

```
starter-files/<course-slug>/<chapter-slug>/<lesson-slug>/
```

Every lesson in the course is downloaded, including free lessons.

### `init` — initialize a study directory

```bash
bootdev-starters init [course] [directory] [-o DIR] [--force] [--run] [--include-readme]
```

Downloads the **first lesson** of the course into the target directory (current directory by default) and writes `.bootdev-current`.

### `next` / `prev` / `refetch` — navigation

```bash
bootdev-starters next    [course] [directory] [--include-readme] [--run]
bootdev-starters prev    [course] [directory] [--include-readme] [--run]
bootdev-starters refetch [course] [directory] [--include-readme] [--run]
```

- `next`: the next lesson; prints a course-completion message when all lessons are done
- `prev`: the previous lesson
- `refetch`: re-download the current lesson and reset `.bootdev-current`

These three commands **force-overwrite** target files (equivalent to `--force`).

### `current` — show the current lesson

```bash
bootdev-starters current [course] --directory DIR
```

Reads `.bootdev-current` first. Without a marker, local files are matched against starter/solution content by similarity (≥ 0.5 counts as a match). Exits silently with code 0 when nothing matches.

### `choice` — multiple-choice lessons, locally

```bash
bootdev-starters choice <lesson> [--submit]
```

Answers questions one by one and prints the score at the end. Without login, results stay local; after logging in, running in an interactive terminal asks whether to submit. `--submit` skips the prompt and submits directly; explicitly requesting submission without login (or with `--no-submit`) errors and exits with code `1`.

### `text` — text lessons, locally

```bash
bootdev-starters text <lesson> [--submit]
```

Shows the prompt and reads one line of input. Without login it is local practice only; after logging in it asks whether to submit, and `--submit` skips the prompt. An explicitly requested submission that fails exits with code `1`.

### `doctor` — check the local environment

```bash
bootdev-starters doctor <lesson> [--directory DIR] [--json]
```

Checks the files and tools this lesson needs locally: starter files, language toolchains (Python / Go / TypeScript / C / Rust), test runners (pytest, tsc, Bun, `go`, `clang`/`cc`), and the Boot.dev SQL API used by SQL lessons. GitHub checks lessons prompt you to prepare a repository URL.

Checks only — it never modifies files and never submits. `--json` prints machine-readable results.

### `run` — run code lessons locally

```bash
bootdev-starters run <lesson> [--directory DIR] [--all] [--submit] [--dry-run]
```

| Argument | Description |
|---|---|
| `--directory DIR` | Local lesson directory, default `.` |
| `--all` | Also run submit-only cases (the cases that run when you click Submit on the web) |
| `--submit` | Submit after local tests pass; also runs submit-only cases |
| `--repo URL` / `--input URL` | Repository URL for GitHub checks lessons |
| `--command CMD` | Commands to run for shell lessons, repeatable |
| `--dry-run` | Only print the submission JSON that would be sent |

Behavior per lesson type:

- `type_code`: runs the entry file and compares stdout line-by-line with the lesson's expected output.
- `type_code_tests`: runs only run cases by default; `--all` or `--submit` also runs submit cases.
- `type_code_sql`: executes the local SQL files through the Boot.dev SQL API and prints the result.
- `type_github_checks`: collects a repository URL and lets the server check it; without `--repo`/`--input`, a real terminal prompts inline and a pipe reads stdin.
- `type_shell`: runs the `--command` commands in local bash or a container and matches them against the lesson checks.
- `type_cli`: bridges to the official `bootdev run` without reimplementing cloud checks.

Test lessons run inside a temporary copy with hidden harness files injected automatically (such as `unit_test.ts` and `munit.h`), so local files are never modified. A missing `go.mod` is filled in temporarily for Go lessons, and TypeScript lessons are type-checked with `tsc --noEmit` first.

Passing locally does not guarantee passing on the server: some courses add hidden cases at submission time.

### `shell` — run shell lessons

```bash
bootdev-starters shell <lesson> \
  [--directory DIR] [--command CMD] [--run-init] \
  [--image IMAGE] [--runtime auto|native|docker|podman|wsl] [--install-wsl]
```

| Argument | Description |
|---|---|
| `--directory DIR` | Local working directory, default the current directory |
| `--command CMD` | Run a single command instead of entering an interactive shell |
| `--run-init` | Run the lesson's `initCommands` first |
| `--image IMAGE` | Docker/Podman image, default `ubuntu:24.04` |
| `--runtime` | Runtime environment, default `auto` |
| `--install-wsl` | Install WSL2 automatically on Windows when no Linux environment is found |

`--runtime auto` resolution order:

1. Linux → local bash
2. `docker` available → Docker
3. `podman` available → Podman
4. Windows with `wsl.exe` → WSL
5. Windows with neither → asks whether to run `wsl --install`

Docker/Podman mount the current directory at `/home/user` inside the container. To force a container on Linux, pass `--runtime docker`.

`--submit` turns each `--command` result into `shellResults` and submits them; each `--command` corresponds to one check in the lesson. Without `--submit`, matching is local only.

### `interview` — mock interview lessons

```bash
bootdev-starters interview <lesson> \
  [--llm-command CMD] \
  [--llm-provider auto|command|openai|anthropic|ollama] \
  [--llm-model MODEL] [--llm-base-url URL]
```

Default `auto` provider selection:

1. `--llm-command` given → use the custom command
2. `OPENAI_API_KEY` set → OpenAI-compatible API
3. `ANTHROPIC_API_KEY` set → Anthropic API
4. None of the above → print a hint and exit (no conversation started)

Ollama must be selected explicitly with `--llm-provider ollama`; the default URL is `http://localhost:11434`.

Local OpenAI-compatible services (`localhost` / `127.0.0.1` / `[::1]`) may omit the API key. Type `/quit` to exit the conversation.

## Local files and state

### Directory layout

```
.
├── .bootdev-current          # current course/lesson (written by init/next/prev/refetch)
├── starter-files/            # default download location for lesson/course
│   └── <course-slug>/
│       └── <chapter-slug>/
│           └── <lesson-slug>/
└── README.md                 # generated with --include-readme
```

### `.bootdev-current`

Tab-separated plain text:

```
<course-slug>\t<chapter-slug>/<lesson-slug>
```

The legacy JSON format is also supported (`lessonUUID` or `lesson` field).

### README and videos

`--include-readme` will:

- render the lesson instructions into `README.md`
- download `.mp4` files referenced by the README into the same directory and rewrite them as local relative paths
- refuse to overwrite existing files unless `--force` is given

### Overwrite rules

| Command | Default behavior |
|---|---|
| `lesson` / `course` | errors when files exist; needs `--force` |
| `init` | errors when files exist; needs `--force` |
| `next` / `prev` / `refetch` | overwrite directly |

## Lesson type support

Starter files can be downloaded for every lesson type. Local running and submission support:

| Type | Local run | Submit | Notes |
|---|---|---|---|
| `type_choice` | ✅ `choice` | ✅ `submit` / `choice --submit` | grade locally, then submit answers |
| `type_text_input` | ✅ `text` | ✅ `submit` / `text --submit` | submits a single text answer |
| `type_interview_chat` | ✅ `interview` | ✅ `submit --input` | local interview needs an LLM; submits the final answer |
| `type_shell` | ✅ `shell` | ✅ `shell --submit` / `submit --command` | submits per-command `shellResults` |
| `type_cli` | official CLI | ✅ bridged | runs `bootdev submit <lesson-uuid>` |
| `type_code` | ✅ `run` | ✅ `run --submit` / `submit` | runs the entry file and compares expected output |
| `type_code_tests` | ✅ `run` | ✅ `run --submit` / `submit` | supports Python / Go / TypeScript / JavaScript / C / Rust |
| `type_code_sql` | ✅ `run` | ✅ `run --submit` / `submit` | executed through the Boot.dev SQL API |
| `type_github_checks` | URL collection | ✅ `submit --repo` | repository checks run server-side |

Local test-lesson details:

| Language | Runner | Default cases | `--all` / `--submit` |
|---|---|---|---|
| Python | pytest | skips `pytest.mark.submit` | includes submit cases |
| Go | `go test` | `withSubmit=false` | `withSubmit=true` |
| TypeScript | Bun / tsx + `tsc --noEmit` | `withSubmit=false` | `withSubmit=true` |
| JavaScript | Bun / node | `withSubmit=false` | `withSubmit=true` |
| C | clang / cc | compiles RUN cases only | runs SUBMIT cases via `BOOTDEV_SUBMIT=1` |
| Rust | cargo test / rustc --test | all | all |

## FAQ

**What happens with free lessons?**

Free_lesson starter files can also be downloaded, run locally, and submitted; the client never blocks on `isFree`. Whether progress is recorded is up to your account permissions: free lessons can usually record progress, paid lessons need a membership. Without permission the server rejects the submission and the client shows the result as-is.

**Why does `type_cli` say it needs the official CLI?**

The check logic for `type_cli` (run commands, compare output) lives in the official CLI. This client does not reimplement it: `run` executes `bootdev run <lesson-uuid>` and `submit` executes `bootdev submit <lesson-uuid>`. `type_github_checks` can now submit a repository URL directly, with GitHub checks performed by the Boot.dev server.

**`next` says "Could not find the current lesson"?**

The current directory has no `.bootdev-current`, and local files do not match any lesson well enough. Run `init` first, or pass the course explicitly.

**Docker is installed, but `auto` used local bash?**

On Linux, `auto` prefers local bash; add `--runtime docker` to force a container. On macOS / Windows, `auto` looks for Docker / Podman / WSL first.

**Does my company network need a proxy?**

httpx reads the `HTTP_PROXY` / `HTTPS_PROXY` / `ALL_PROXY` environment variables.

**Will it read my Boot.dev credentials?**

Only login, progress reads, and submissions read them. Anonymous commands never attach a token; `--anonymous` forces saved credentials to be ignored. Credentials share the config file with the official CLI, but installing the official CLI is not required.

**Where is the config file?**

Lookup order:

1. `--config PATH`
2. `BOOTDEV_CONFIG`
3. `$XDG_CONFIG_HOME/bootdev/config.yaml`
4. `~/.config/bootdev/config.yaml`
5. `~/.bootdev.yaml`

When none exist, `$XDG_CONFIG_HOME/bootdev/config.yaml` (when XDG is set) or `~/.bootdev.yaml` is created. The file is written atomically with `0600` permissions, and unknown keys (such as the official `color`) are preserved.

## Exit codes

| Code | Meaning |
|---|---|
| `0` | success (including `current` finding no lesson, and submit result `noop`) |
| `1` | runtime error, network error, file conflict, external command failure, submit result `failure`/`system-error` |

Errors are printed to stderr in the form `error: ...`.

## Development

```bash
uv sync
uv run ruff check src tests
uv run ty check src tests
uv run python -m unittest discover -s tests
```

`ruff` handles linting and `ty` handles type checking. Run all three before committing.

## Developer docs

- [docs/architecture.md](docs/architecture.md): module layout, dependency direction, auth/refresh flow, why httpx
- [docs/progress-model.md](docs/progress-model.md): official frontend progress model, submission flow, endpoints and payloads
