# Boot.dev 进度与提交模型（源码级笔记）

[English](progress-model.md) | **简体中文**

来源：Boot.dev Nuxt 生产 bundle（分析副本在本地 `res/bootdev-js/`，已被 `.gitignore` 忽略）。以下结论均来自 beautify 后的源码，不是猜测。

## 数据结构

前端唯一权威进度在 courses store：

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

- 进度只有 `isComplete` / `isReset` 两个布尔值，没有分数。
- 百分比由 UI 用 `calcNumCompleteLessons / calcNumTotalLessons` 现算。

## 进度从哪里来（三个写入口）

| 入口 | 请求 | 范围 |
|---|---|---|
| 初次加载 | `GET /v1/dashboard_content[?courseUUID=]` | 只写入当前课程的 `currentCourseProgress` |
| 打开课时 | `GET /v1/course_progress_by_lesson/{lessonUUID}` | 整门课全量覆盖 |
| 提交成功 | 先乐观翻转单课时，再 `GET /v1/course_progress_by_lesson/{lessonUUID}` | 整门课全量覆盖 |

注意：`course_progress_by_lesson` 的参数是**课时 UUID**，返回体中才包含 `courseUUID`。传课程 UUID 会得到 `404 {"error":"Course UUID not found"}`。

`dashboard_content.currentPathProgress` 是 `courseUUID → 摘要` 的映射，只用于路径卡片的百分比，不是完整进度。

## 提交时序

```
POST /v1/lessons/{lessonUUID}/
  body = payload
       + contentLastMod   (课内容的 lastMod)
       + userTimezone

→ submission event:
  {
    eventUUID, resultSlug, resultMessage,
    xpReward, xpBreakdown,
    submissionType, lessonUUID, courseUUID, ...
  }
```

前端 `onLessonCompletion(event)`：

1. 用 `eventUUID` 去重（内存保留最近 64 个）。
2. `resultSlug === "success"`：
   - 乐观更新成就（`successCount++`、streak/armor）；
   - 乐观更新 XP / embers；
   - 乐观翻转该课时 `isComplete=true, isReset=false`；
   - `GET /v1/course_progress_by_lesson/{lessonUUID}` 整门课覆盖；
   - `GET /v1/lessons/next_cli`；
   - `GET /v1/lesson_completion_feed`；
   - dashboard 消息、spellbook 解锁检查。
3. `resultSlug === "failure"`：只处理 armor/streak，不动进度。
4. `resultSlug === "noop"`：只提示 `resultMessage`（例如重复提交不再给 XP）。
5. `resultSlug === "system-error"`：报错。

关键结论：**提交响应本身不返回进度状态**。拿到 `success` 后必须重新拉一次 `course_progress_by_lesson`，CLI 也应如此，不需要模拟前端的乐观更新。

## 相关端点

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/v1/static/courses/overview` | 课程概览（匿名） |
| GET | `/v1/static/lessons/{uuid}` | 课时内容（匿名） |
| GET | `/v1/courses/{courseUUID}` | 课程结构（匿名） |
| GET | `/v1/dashboard_content` | 当前课程、当前课时、当前课程进度 |
| GET | `/v1/course_progress_by_lesson/{lessonUUID}` | 整门课进度 |
| GET | `/v1/users/lessons/{lessonUUID}` | 用户课时数据 |
| GET | `/v1/users/lessons/{lessonUUID}/code_history` | 代码历史 |
| GET | `/v1/lessons/next_cli` | 下一个 CLI 课时；404 表示没有 |
| GET | `/v1/lesson_completion_feed` | 最近完成记录 |
| POST | `/v1/lessons/{uuid}/` | 提交课时（注意尾斜杠） |
| POST | `/v1/challenges/{uuid}/` | 提交 challenge |
| POST | `/v1/compile/{go,rust,c}` | 编译代码 |
| POST | `/v1/courses_sql_api` | 执行 SQL |

## payload 形状

前端调用点（beautify 后的 bundle）：

```js
he = e => submitCallback({inputs: e})                       // 选择题
de = e => submitCallback({input: e})                        // 文本 / 面试 / GitHub checks
ue = (e, t) => submitCallback({input: e, files: t, codeLastModAt})
ge = (e, t, n) => submitCallback({files: n, headings: e, rows: t, codeLastModAt})
_e = e => submitCallback({shellResults: e})                 // shell
```

对应 payload：

| 课型 | payload |
|---|---|
| `type_choice` | `{"inputs": [answer, ...]}` |
| `type_text_input` | `{"input": "..."}` |
| `type_interview_chat` | `{"input": "..."}` |
| `type_shell` | `{"shellResults": [...]}` |
| `type_code` / `type_code_tests` | `{"input": <本地运行 stdout>, "files": [{name, content, isHidden, isReadonly}], "codeLastModAt"?}`；`input` 是编辑器收集的运行输出（CodeEditor 的 `submitCallback(on(U.value), t.files)`，`t.files` 为全部文件原样对象），不是 stdin；发空字符串会判 `failure` |

代码提交的完整形状（逐项对照前端 bundle，非猜测）：

- 提交入口：CodeEditor 运行后调 `submitCallback(on(U.value), t.files)`，其中 `t.files = currentFiles.map(e => ({...e}))` 为运行开始时的文件快照；`on()` 把输出块拼接（字符串原样、对象 JSON 化）。
- `currentFiles` = 课时 `starterFiles` 原数组的深拷贝（`st()` 返回原始数组、`tt()` 为 JSON 深拷贝），不按 hidden/readonly 过滤；条目字段恰为 API 返回的 `{name, content, isHidden, isReadonly}`。可编辑文件的 `content` 为编辑器当前内容，其余为 starter 内容。
- `ue(e, t) => submitCallback({input: e, files: t, codeLastModAt: source.codeLastMod})`；页面层只追加 `contentLastMod: lesson.lastMod`，请求层追加 `userTimezone`，不改动 `input`/`files`。
- SQL 同理：`ge(headings, rows, files)`，`files` 为同一份全量文件对象。
| `type_code_sql` | `{"files", "headings", "rows", "codeLastModAt"}` |
| `type_github_checks` | `{"input": "<repo URL>"}` |
| `type_cli` | 由官方 CLI 构造 `cliResults` |

`contentLastMod` 与 `userTimezone` 由提交层统一注入，课型 payload 不用重复带。`contentLastMod` 取课时的 `lastMod`，不是 `codeLastMod`。

## 登录后接口实测

| 端点 | 响应形态 |
|---|---|
| `GET /v1/users/me` | `{"handle": "..."}` |
| `GET /v1/dashboard_content` | `currentCourse`、`currentCourseProgress`、`currentLessonUUID`、`currentPath`、`currentPathProgress` |
| `GET /v1/course_progress_by_lesson/{lessonUUID}` | `{"courseUUID": "...", "chapters": [...]}` |
| `GET /v1/lesson_completion_feed` | 列表；元素含 `eventID`、`uuid`、`user{name,handle,uuid,level}`、`courseName` |
| `GET /v1/lessons/next_cli` | 下一个 CLI 课时；404 表示没有 |

## 对 CLI 的含义

- 匿名模式可以读课程/课时/答案，但**不能**读用户进度、不能提交。
- 登录后提交成功，只需一次 `course_progress_by_lesson/{lessonUUID}` 即可同步权威进度。
- 不要依赖 `dashboard_content` 做全量进度；它只覆盖当前课程。
- 自动保存只写 localStorage，没有服务端草稿端点，CLI 不需要同步草稿。

## 本客户端的提交实测

以下结果来自真实账号和服务端，不是 mock：

| 场景 | 结果 |
|---|---|
| shell 正确命令 | `resultSlug: success`；`shellResults` 每条为 `{command, commandExists, exitCode, stdout, stderr}` |
| shell 错误输出 | `resultSlug: failure`，响应含 `structuredErrShell`（`failedCheckIndex`、`failedExpectationIndex`、`error`） |
| SQL | `POST /v1/courses_sql_api` 匿名可用，返回 `{"Headings": [...], "Rows": [[...]]}`；真实提交已验证成功（已完成课重交返回 `success`）。多个 `.sql` 文件必须按文件名顺序执行（`001_up.sql` 建表在 `002_main.sql` 查询之前），payload 顺序是 main 在前。 |
| code_tests (C) | 按上表形状（`input`=本地测试输出、全量文件原样对象）真实提交返回 `success`；`input=""` 或文件用 `{name, content}` 子集时返回 `failure` |
| code (Python/Go 输出课) | 已完成课时重交均返回 `success`（`input`=程序 stdout） |
| code_tests (Python/Go/TS) | 账号下无已完成的对应课时，未做真实提交；提交形状与 C 共用同一构造，本地运行已回归通过 |
| GitHub checks | `{"input": "<repo URL>"}` 被接受；不存在的仓库返回 `failure` 和 GitHub API 的 `404` 诊断 |

免费/付费只影响进度记录：课时内容都可以匿名读取；能否写入进度由账号权限和课时本身的免费状态决定，提交被拒绝时服务端返回 `failure` 或 `noop`，客户端不会在本地预先拦截。
