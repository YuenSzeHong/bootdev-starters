# 架构

[English](architecture.md) | **简体中文**

## 模块

```
src/bootdev_starters/
├── cli.py         argparse、命令入口、main()
├── config.py      API_ROOT、DEFAULT_COURSE、USER_AGENT
├── http.py        httpx 封装、带状态码的异常、JSON 解析
├── api.py         公共 API：课程概览、课程、课时、course_lessons()
├── auth.py        配置发现、OTP 登录、登出、token 刷新、Session
├── private.py     登录后 API：用户、进度、next_cli、completion feed
├── submit.py      按课型构造 payload、提交、结果描述
├── content.py     starter files、README 渲染、视频下载、写盘
├── state.py       .bootdev-current、current 检测、next/prev 导航
├── runners.py     choice/text/shell/interview 运行器与 LLM 调用
├── languages.py   语言规格、入口/测试文件、工具链发现
├── localrun/      doctor/run，按语言拆分（见下）
└── __main__.py    python -m bootdev_starters
```

`localrun/` 包内部按语言拆分，每个 runner 提供统一接口
`checks(directory, language, needs_tests)`、`run_output(...)`、`run_tests(...)`：

```
src/bootdev_starters/localrun/
├── __init__.py          按语言分发 type_code/type_code_tests，命令入口
├── common.py            CheckResult/RunOutcome、子进程、lesson_copy、harness 注入、提交收尾
├── python_runner.py     pytest；submit 用例用 -m "not submit" 切换
├── go_runner.py         go test；临时 go.mod；withSubmit 补丁
├── typescript_runner.py TS/JS 共用；先 tsc --noEmit；unit_test.* 的 withSubmit 补丁
├── c_runner.py          clang/cc/gcc；注入内置 munit.h（全量断言宏）；BOOTDEV_SUBMIT 切换
├── rust_runner.py       cargo 或 rustc --test
├── sql_runner.py        调用 Boot.dev SQL API 并渲染结果表
├── shell_runner.py      捕获 --command、匹配 shell checks、构造 shellResults 提交
├── github_runner.py     repository_url（flag/交互提示/管道 stdin）
├── cli_lesson.py        type_cli 桥接到官方 bootdev 二进制
└── doctor.py            doctor_checks()/doctor_lesson()
```

C runner 的编译参数 `-std=gnu11 -Dnullptr=NULL -include stddef.h`：覆盖课程里
的 C23 `nullptr`（旧编译器在 `-std=c11` 下会直接报错），且不依赖 TU 自己包含
标准头。注入的 `munit.h` 覆盖真实 C 课程用到的全部断言宏
（int/uint/uchar/uint8-64/ulong/size/double/double_equal/ptr_equal/null 等，
签名与课程一致，包括带消息参数的变体）。

依赖方向（箭头表示 import）：

```
cli ──> api ──> http ──> config
 │
 ├──> auth ──> http, config
 ├──> private ──> auth, http
 ├──> submit ──> auth, content
 ├──> runners ──> api, auth, content, http, submit, localrun.shell_runner（懒导入）
 ├──> state ──> api, content, runners
 ├──> localrun ──> api, auth, content, languages, submit
 │       └──>（不依赖 runners；shell 运行时选择由 runners 懒导入本包）
 └──> content ──> http, config
```

约束：

- `auth` 不依赖任何命令模块；`cli` 只做参数解析和命令编排。
- `content` 不依赖 `state` / `runners`，保持可单独测试。
- `state` 单向依赖 `runners`（`save_course_lesson` 会触发 `maybe_run_lesson`），反向没有依赖，因此不存在循环导入。
- `localrun` 只负责本地执行、harness 注入和本地检查；命令编排留在 `cli`。
  语言之间不互相 import，只经 `common` 共享子进程/副本/提交逻辑。
- `languages` 不依赖项目内其它模块，可单独测试。
- `api` / `private` 只负责取数据，不打印、不写盘；`submit` 只负责构造和发送提交。
- `http` 不知道认证细节；Bearer 头和刷新逻辑在 `auth.Session`。

## 双模式

每个需要登录的命令都经过 `Session.open()`：

```
Session.open(config, anonymous=args.anonymous, require=...)
  ├─ --anonymous ──────────────> None（或 AuthExpired）
  ├─ 没有 access/refresh token ─> None（或 AuthExpired）
  └─ 有 token ─────────────────> Session
```

匿名命令只走 `api.py` 的公开端点；`progress`、`submit` 使用 `require=True`，未登录时直接报错并提示 `login`。`status` 不要求登录，只报告当前状态。

## 认证与配置

配置文件格式与官方 CLI 相同，查找顺序也一致：

1. `--config PATH`
2. `BOOTDEV_CONFIG`
3. `$XDG_CONFIG_HOME/bootdev/config.yaml`
4. `~/.config/bootdev/config.yaml`
5. `~/.bootdev.yaml`

都不存在时创建 `$XDG_CONFIG_HOME/bootdev/config.yaml`（设置了 XDG 时）或 `~/.bootdev.yaml`。读取时保留未知键（例如 `color`）；`BD_*` 环境变量（`BD_ACCESS_TOKEN`、`BD_API_URL` 等）优先于文件值。

写入使用同目录临时文件 + `os.replace`，权限 `0600`。刷新 token 会轮换 refresh token，因此刷新过程持有 `<config>.lock` 文件锁，并在锁内重新读取配置：

- 磁盘上的 `refresh_token` 已被其它进程轮换 → 直接采用，不重复刷新。
- 仍然是自己持有的 token → 调用 `POST /v1/auth/refresh`，写回新 token 和 `last_refresh`。
- 请求返回 401 → 强制刷新一次并重试一次；仍失败则抛 `AuthExpired`。

只有 `last_refresh` 早于 55 分钟时才主动刷新，与官方 CLI 一致。会员权限不在 token 里，由服务端按 `UserUUID` 判定；客户端把 402 和带有 `Not a member` 的 403 映射为 `MembershipRequired`。

## 请求流

公共数据：

```
命令
  → api.<endpoint>()
  → http.fetch_json()
  → httpx（30s 超时，跟随重定向）
  → JSON
  → content / state（渲染、写文件、更新 .bootdev-current）
```

登录后数据：

```
命令
  → private.<endpoint>(session)
  → Session.request()
  → ensure_fresh()（必要时加锁刷新）
  → httpx（Bearer access_token）
  → 401 时刷新并重试一次
  → JSON
```

提交：

```
lesson_payload(uuid)
  → submit.build_payload(lesson, answers/input/directory)
  → submission_body()：payload + contentLastMod + userTimezone
  → POST /v1/lessons/{uuid}/
  → resultSlug: success / failure / noop / system-error
```

`contentLastMod` 来自课时 payload 的 `lastMod`；代码题另带 `codeLastModAt`（来自 `codeLastMod`）。`userTimezone` 优先取 `TZ`，否则读 `/etc/timezone` 或 `/etc/localtime`，最后回退 `UTC`。

## 为什么用 httpx

- `urllib` 的 `HTTPError`/`URLError` 分支和 header 组装太啰嗦。
- `httpx` 自带 `base_url`、超时、重定向、`raise_for_status()`。
- 测试可用 `httpx.MockTransport`，不启服务器也能覆盖刷新、401 重试和提交分支。
- CLI 只用同步 `Client`，不引入 async 复杂度。

## 本地运行

`doctor` 和 `run` 都由 `localrun/` 包实现（按语言分发）：

- `doctor_checks()` 根据课时类型检查 starter files、语言工具链、测试运行器、SQL API 或官方 CLI。
- `type_code` 直接运行入口文件，并用 `output_matches()` 与 `codeExpectedOutput` 比较。
- `type_code_tests` 在 `lesson_copy()` 的临时目录里运行；`inject_harness_files()` 会把 `isHidden` 的测试 harness（`unit_test.ts`、`munit.h` 等）写入副本。
- Go 缺少 `go.mod` 时写入临时 module；TypeScript 先跑 `tsc --noEmit`；C 编译时注入内置 `munit.h`（含 `nullptr` 兼容）。
- run-only 与 submit 用例通过语言各自开关切换：pytest 的 `-m "not submit"`、Go/TS 的 `withSubmit`、C 的 `BOOTDEV_SUBMIT` 环境变量。
- `--submit` 在本地通过后复用 `submit.py` 的提交路径；本地失败时不会提交。

## 自调用

`maybe_run_lesson()` 在用户同意后以子进程运行对应课时命令：

```python
[sys.executable, "-m", "bootdev_starters.cli", command, lesson_ref]
```

同时把 `src/` 注入子进程的 `PYTHONPATH`，因此：

- `uv run` / 已安装：正常工作；
- 仓库内直接跑 `./bootdev-starters`（未安装）：也能正常工作。

不要改回 `[sys.executable, __file__, ...]`：拆分后 `__file__` 是 `runners.py`，直接执行会因相对导入失败。

## 本地状态

`.bootdev-current` 是项目内的唯一学习状态，两种历史格式都兼容：

```
<course-slug>\t<chapter-slug>/<lesson-slug>
```

或 JSON：

```json
{"course": "learn-memory-management-c", "lessonUUID": "..."}
```

`state.current_lesson()` 优先读 marker；没有 marker 时用 starter/solution 文件内容与本地文件做相似度匹配（阈值 0.5）。

登录凭据不属于项目状态，始终放在用户配置目录。

## 路线图

已完成：登录/登出/状态、进度读取、choice/text/code/shell/SQL/GitHub 提交、type_cli 桥接、doctor/run 本地运行。

后续：

1. 用真实 API 验证 Python/Go/TypeScript 测试课提交（需要各语言有一节已完成课时；SQL 与 GitHub checks 提交已验证）。
2. 把 pytest 加入开发依赖，避免依赖全局安装。
3. 为 `Session` 刷新竞争、payload 构造、进度汇总补自动化测试。

进度模型和提交细节见 [progress-model.zh-CN.md](progress-model.zh-CN.md)。
