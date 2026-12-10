# Architecture

**English** | [简体中文](architecture.zh-CN.md)

## Modules

```
src/bootdev_starters/
├── cli.py         argparse, command entry points, main()
├── config.py      API_ROOT, DEFAULT_COURSE, USER_AGENT
├── http.py        httpx wrapper, exceptions with status codes, JSON parsing
├── api.py         public API: course overview, courses, lessons, course_lessons()
├── auth.py        config discovery, OTP login, logout, token refresh, Session
├── private.py     authenticated API: user, progress, next_cli, completion feed
├── submit.py      build payloads per lesson type, submit, describe results
├── content.py     starter files, README rendering, video downloads, writing files
├── state.py       .bootdev-current, current-lesson detection, next/prev navigation
├── runners.py     runners for choice/text/shell/interview, LLM calls
├── languages.py   language specs, entry/test files, toolchain discovery
├── localrun/      doctor/run, split by language (see below)
└── __main__.py    python -m bootdev_starters
```

Inside the `localrun/` package, each language has its own runner module with a
uniform interface — `checks(directory, language, needs_tests)`,
`run_output(...)`, and `run_tests(...)`:

```
src/bootdev_starters/localrun/
├── __init__.py          dispatch type_code/type_code_tests by language, command entry points
├── common.py            CheckResult/RunOutcome, subprocesses, lesson_copy, harness injection, submission tail
├── python_runner.py     pytest; submit cases toggled with -m "not submit"
├── go_runner.py         go test; temporary go.mod; withSubmit patch
├── typescript_runner.py shared TS/JS runner; tsc --noEmit first; withSubmit patch for unit_test.*
├── c_runner.py          clang/cc/gcc; injected built-in munit.h (full assert macros); BOOTDEV_SUBMIT toggle
├── rust_runner.py       cargo or rustc --test
├── sql_runner.py        calls the Boot.dev SQL API and renders result tables
├── shell_runner.py      captures --command runs, matches shell checks, builds shellResults submissions
├── github_runner.py     repository_url (flag / interactive prompt / piped stdin)
├── cli_lesson.py        bridges type_cli lessons to the official bootdev binary
└── doctor.py            doctor_checks()/doctor_lesson()
```

The C runner compiles with `-std=gnu11 -Dnullptr=NULL -include stddef.h`,
covering the C23 `nullptr` used in courses (older compilers reject it under
`-std=c11`) without requiring each translation unit to include standard
headers itself. The injected `munit.h` covers every assertion macro used by
real C courses (int/uint/uchar/uint8–64/ulong/size/double/double_equal/
ptr_equal/null, etc.), with signatures matching the courses, including the
message-argument variants.

Dependency direction (arrows mean "imports"):

```
cli ──> api ──> http ──> config
 │
 ├──> auth ──> http, config
 ├──> private ──> auth, http
 ├──> submit ──> auth, content
 ├──> runners ──> api, auth, content, http, submit, localrun.shell_runner (lazy import)
 ├──> state ──> api, content, runners
 ├──> localrun ──> api, auth, content, languages, submit
 │       └──> (does not depend on runners; shell runtime selection is lazy-imported from here by runners)
 └──> content ──> http, config
```

Constraints:

- `auth` depends on no command modules; `cli` only does argument parsing and command orchestration.
- `content` does not depend on `state` / `runners`, so it stays independently testable.
- `state` depends one-way on `runners` (`save_course_lesson` triggers `maybe_run_lesson`), with no reverse dependency, so there are no circular imports.
- `localrun` only handles local execution, harness injection, and local checks; command orchestration stays in `cli`.
  Languages never import each other; they share subprocess/copy/submission logic through `common` only.
- `languages` depends on no other project module and is independently testable.
- `api` / `private` only fetch data — no printing, no writing; `submit` only constructs and sends submissions.
- `http` knows nothing about authentication; Bearer headers and refresh logic live in `auth.Session`.

## Dual mode

Every command that needs login goes through `Session.open()`:

```
Session.open(config, anonymous=args.anonymous, require=...)
  ├─ --anonymous ──────────────> None (or AuthExpired)
  ├─ no access/refresh token ──> None (or AuthExpired)
  └─ has token ────────────────> Session
```

Anonymous commands only use the public endpoints in `api.py`; `progress` and
`submit` use `require=True` and error immediately (pointing at `login`) when
not logged in. `status` does not require login; it only reports current state.

## Authentication and config

The config file format matches the official CLI, as does the lookup order:

1. `--config PATH`
2. `BOOTDEV_CONFIG`
3. `$XDG_CONFIG_HOME/bootdev/config.yaml`
4. `~/.config/bootdev/config.yaml`
5. `~/.bootdev.yaml`

When none exist, `$XDG_CONFIG_HOME/bootdev/config.yaml` (when XDG is set) or
`~/.bootdev.yaml` is created. Unknown keys (such as `color`) are preserved on
read; `BD_*` environment variables (`BD_ACCESS_TOKEN`, `BD_API_URL`, etc.)
take precedence over file values.

Writes use a same-directory temp file + `os.replace` with `0600` permissions.
Token refresh rotates the refresh token, so refreshing holds a
`<config>.lock` file lock and re-reads the config inside the lock:

- The on-disk `refresh_token` was already rotated by another process → adopt it, do not refresh again.
- Still our own token → call `POST /v1/auth/refresh` and write back the new token and `last_refresh`.
- Request returns 401 → force-refresh once and retry once; still failing raises `AuthExpired`.

Proactive refresh only happens when `last_refresh` is older than 55 minutes,
matching the official CLI. Membership is not in the token; the server decides
by `UserUUID`. The client maps 402 and 403 responses containing
`Not a member` to `MembershipRequired`.

## Request flow

Public data:

```
command
  → api.<endpoint>()
  → http.fetch_json()
  → httpx (30s timeout, follows redirects)
  → JSON
  → content / state (rendering, writing files, updating .bootdev-current)
```

Authenticated data:

```
command
  → private.<endpoint>(session)
  → Session.request()
  → ensure_fresh() (locked refresh when needed)
  → httpx (Bearer access_token)
  → on 401, refresh and retry once
  → JSON
```

Submission:

```
lesson_payload(uuid)
  → submit.build_payload(lesson, answers/input/directory)
  → submission_body(): payload + contentLastMod + userTimezone
  → POST /v1/lessons/{uuid}/
  → resultSlug: success / failure / noop / system-error
```

`contentLastMod` comes from the lesson payload's `lastMod`; code lessons also
carry `codeLastModAt` (from `codeLastMod`). `userTimezone` prefers `TZ`, then
reads `/etc/timezone` or `/etc/localtime`, and finally falls back to `UTC`.

## Why httpx

- `urllib` makes `HTTPError`/`URLError` branching and header assembly tedious.
- `httpx` provides `base_url`, timeouts, redirects, and `raise_for_status()`.
- Tests can use `httpx.MockTransport`, covering refresh, 401 retry, and submission branches without a server.
- The CLI uses only the synchronous `Client`, avoiding async complexity.

## Local running

`doctor` and `run` are implemented by the `localrun/` package (dispatched by language):

- `doctor_checks()` checks starter files, language toolchains, test runners, the SQL API, or the official CLI, depending on lesson type.
- `type_code` runs the entry file directly and compares output with `codeExpectedOutput` via `output_matches()`.
- `type_code_tests` runs in the temporary directory from `lesson_copy()`; `inject_harness_files()` writes hidden test harnesses (`unit_test.ts`, `munit.h`, etc.) into the copy.
- Go lessons get a temporary `go.mod` when missing; TypeScript runs `tsc --noEmit` first; C compilation injects the built-in `munit.h` (including `nullptr` compatibility).
- Run-only vs submit cases switch per language: pytest's `-m "not submit"`, Go/TS `withSubmit`, C's `BOOTDEV_SUBMIT` environment variable.
- `--submit` reuses `submit.py`'s submission path after local tests pass; local failures never submit.

## Self-invocation

After the user agrees, `maybe_run_lesson()` runs the matching lesson command as a subprocess:

```python
[sys.executable, "-m", "bootdev_starters.cli", command, lesson_ref]
```

It also injects `src/` into the child's `PYTHONPATH`, so both of these work:

- `uv run` / installed: normal operation;
- running `./bootdev-starters` directly from the repo (not installed): also works.

Do not change this back to `[sys.executable, __file__, ...]`: after the
split, `__file__` is `runners.py`, and executing it directly fails on relative imports.

## Local state

`.bootdev-current` is the only learning state inside a project, and both historical formats are supported:

```
<course-slug>\t<chapter-slug>/<lesson-slug>
```

or JSON:

```json
{"course": "learn-memory-management-c", "lessonUUID": "..."}
```

`state.current_lesson()` reads the marker first; without one, it makes a
similarity match (threshold 0.5) between local files and starter/solution contents.

Login credentials are not project state; they always live in the user config directory.

## Roadmap

Done: login/logout/status, progress reading, choice/text/code/shell/SQL/GitHub submission, type_cli bridging, doctor/run local execution.

Next:

1. Verify Python/Go/TypeScript test-lesson submissions against the real API (needs a completed lesson per language; SQL and GitHub checks submissions are already verified).
2. Add pytest to the dev dependencies instead of relying on a global install.
3. Add automated tests for `Session` refresh races, payload construction, and progress summarization.

Progress model and submission details: see [progress-model.md](progress-model.md).
