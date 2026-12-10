# Boot.dev progress and submission model (source-level notes)

**English** | [简体中文](progress-model.zh-CN.md)

Source: the Boot.dev Nuxt production bundle (analysis copy in local `res/bootdev-js/`, ignored by `.gitignore`). Everything below comes from the beautified source, not guesswork.

## Data structures

The frontend's single source of truth for progress is the courses store:

```js
courseProgress: Map<courseUUID, {
  courseUUID,
  chapters: [
    { uuid, title, lessons: [
      { uuid, title, isRequired, isComplete, isReset }
    ]}
  ]
}>
```

- Progress is just two booleans, `isComplete` / `isReset`; there is no score.
- Percentages are computed by the UI with `calcNumCompleteLessons / calcNumTotalLessons`.

## Where progress comes from (three write paths)

| Entry point | Request | Scope |
|---|---|---|
| First load | `GET /v1/dashboard_content[?courseUUID=]` | writes only the current course's `currentCourseProgress` |
| Opening a lesson | `GET /v1/course_progress_by_lesson/{lessonUUID}` | overwrites the whole course |
| Successful submission | optimistically flip the single lesson, then `GET /v1/course_progress_by_lesson/{lessonUUID}` | overwrites the whole course |

Note: the `course_progress_by_lesson` parameter is a **lesson UUID**; the response contains `courseUUID`. Passing a course UUID returns `404 {"error":"Course UUID not found"}`.

`dashboard_content.currentPathProgress` is a `courseUUID → summary` map used only for path-card percentages, not full progress.

## Submission sequence

```
POST /v1/lessons/{lessonUUID}/
  body = payload
       + contentLastMod   (lesson content's lastMod)
       + userTimezone

→ submission event:
  {
    eventUUID, resultSlug, resultMessage,
    xpReward, xpBreakdown,
    submissionType, lessonUUID, courseUUID, ...
  }
```

Frontend `onLessonCompletion(event)`:

1. Deduplicate by `eventUUID` (keeps the last 64 in memory).
2. `resultSlug === "success"`:
   - optimistically update achievements (`successCount++`, streak/armor);
   - optimistically update XP / embers;
   - optimistically flip that lesson to `isComplete=true, isReset=false`;
   - `GET /v1/course_progress_by_lesson/{lessonUUID}` overwrites the whole course;
   - `GET /v1/lessons/next_cli`;
   - `GET /v1/lesson_completion_feed`;
   - dashboard message, spellbook unlock checks.
3. `resultSlug === "failure"`: handles armor/streak only; progress untouched.
4. `resultSlug === "noop"`: only surfaces `resultMessage` (e.g. duplicate submissions no longer award XP).
5. `resultSlug === "system-error"`: errors out.

Key conclusion: **the submission response itself carries no progress state**. After a `success`, course progress must be re-fetched with `course_progress_by_lesson`; the CLI does the same and needs no optimistic-update mimicry.

## Related endpoints

| Method | Path | Description |
|---|---|---|
| GET | `/v1/static/courses/overview` | course overview (anonymous) |
| GET | `/v1/static/lessons/{uuid}` | lesson content (anonymous) |
| GET | `/v1/courses/{courseUUID}` | course structure (anonymous) |
| GET | `/v1/dashboard_content` | current course, current lesson, current course progress |
| GET | `/v1/course_progress_by_lesson/{lessonUUID}` | whole-course progress |
| GET | `/v1/users/lessons/{lessonUUID}` | per-user lesson data |
| GET | `/v1/users/lessons/{lessonUUID}/code_history` | code history |
| GET | `/v1/lessons/next_cli` | next CLI lesson; 404 means none |
| GET | `/v1/lesson_completion_feed` | recent completions |
| POST | `/v1/lessons/{uuid}/` | submit a lesson (note the trailing slash) |
| POST | `/v1/challenges/{uuid}/` | submit a challenge |
| POST | `/v1/compile/{go,rust,c}` | compile code |
| POST | `/v1/courses_sql_api` | execute SQL |

## Payload shapes

Frontend call sites (beautified bundle):

```js
he = e => submitCallback({inputs: e})                       // multiple choice
de = e => submitCallback({input: e})                        // text / interview / GitHub checks
ue = (e, t) => submitCallback({input: e, files: t, codeLastModAt})
ge = (e, t, n) => submitCallback({files: n, headings: e, rows: t, codeLastModAt})
_e = e => submitCallback({shellResults: e})                 // shell
```

Corresponding payloads:

| Lesson type | Payload |
|---|---|
| `type_choice` | `{"inputs": [answer, ...]}` |
| `type_text_input` | `{"input": "..."}` |
| `type_interview_chat` | `{"input": "..."}` |
| `type_shell` | `{"shellResults": [...]}` |
| `type_code` / `type_code_tests` | `{"input": <local run stdout>, "files": [{name, content, isHidden, isReadonly}], "codeLastModAt"?}`; `input` is the run output collected by the editor (CodeEditor's `submitCallback(on(U.value), t.files)`, with `t.files` the full file objects as-is), not stdin; sending an empty string grades as `failure` |

The full code-submission shape (checked item by item against the frontend bundle, not guessed):

- Submission entry: after running, CodeEditor calls `submitCallback(on(U.value), t.files)`, where `t.files = currentFiles.map(e => ({...e}))` is a snapshot of the files taken when the run started; `on()` concatenates output chunks (strings as-is, objects JSON-stringified).
- `currentFiles` is a deep copy of the lesson's raw `starterFiles` array (`st()` returns the raw array, `tt()` is a JSON deep copy), with no filtering by hidden/readonly; entries have exactly the API's `{name, content, isHidden, isReadonly}` fields. Editable files carry their current editor content; all others carry starter content.
- `ue(e, t) => submitCallback({input: e, files: t, codeLastModAt: source.codeLastMod})`; the page layer only appends `contentLastMod: lesson.lastMod`, and the request layer appends `userTimezone` — neither modifies `input`/`files`.
- SQL works the same way: `ge(headings, rows, files)`, with `files` the same full set of file objects.
| `type_code_sql` | `{"files", "headings", "rows", "codeLastModAt"}` |
| `type_github_checks` | `{"input": "<repo URL>"}` |
| `type_cli` | `cliResults` built by the official CLI |

`contentLastMod` and `userTimezone` are injected uniformly by the submission layer; per-type payloads do not repeat them. `contentLastMod` comes from the lesson's `lastMod`, not `codeLastMod`.

## Authenticated endpoint measurements

| Endpoint | Response shape |
|---|---|
| `GET /v1/users/me` | `{"handle": "..."}` |
| `GET /v1/dashboard_content` | `currentCourse`, `currentCourseProgress`, `currentLessonUUID`, `currentPath`, `currentPathProgress` |
| `GET /v1/course_progress_by_lesson/{lessonUUID}` | `{"courseUUID": "...", "chapters": [...]}` |
| `GET /v1/lesson_completion_feed` | list; elements contain `eventID`, `uuid`, `user{name,handle,uuid,level}`, `courseName` |
| `GET /v1/lessons/next_cli` | next CLI lesson; 404 means none |

## Implications for this CLI

- Anonymous mode can read courses/lessons/answers, but **cannot** read user progress or submit.
- After a logged-in submission succeeds, one `course_progress_by_lesson/{lessonUUID}` call syncs authoritative progress.
- Do not rely on `dashboard_content` for whole-course progress; it only covers the current course.
- Autosave writes only to localStorage; there is no server draft endpoint, so the CLI needs no draft sync.

## This client's submission measurements

The following results come from a real account and the real server, not mocks:

| Scenario | Result |
|---|---|
| shell, correct command | `resultSlug: success`; each `shellResults` entry is `{command, commandExists, exitCode, stdout, stderr}` |
| shell, wrong output | `resultSlug: failure`, with `structuredErrShell` in the response (`failedCheckIndex`, `failedExpectationIndex`, `error`) |
| SQL | `POST /v1/courses_sql_api` works anonymously and returns `{"Headings": [...], "Rows": [[...]]}`; real submission verified successful (re-submitting a completed lesson returns `success`). Multiple `.sql` files must execute in filename order (`001_up.sql` creates the table before `002_main.sql` queries it), even though the payload lists main first. |
| code_tests (C) | with the shape above (`input` = local test output, full file objects as-is), a real submission returns `success`; `input=""` or reduced `{name, content}`-only files return `failure` |
| code (Python/Go output lessons) | re-submitting completed lessons returns `success` (`input` = program stdout) |
| code_tests (Python/Go/TS) | no completed lessons exist on this account, so no real submission has been made; the submission shape shares the C construction, and local runs are regression-tested |
| GitHub checks | `{"input": "<repo URL>"}` is accepted; a nonexistent repository returns `failure` with a GitHub API `404` diagnostic |

Free vs paid only affects progress recording: lesson content is always anonymously readable; whether progress can be written is decided by account permissions and the lesson's free status. When a submission is rejected, the server returns `failure` or `noop`, and the client surfaces the result as-is instead of pre-blocking.
