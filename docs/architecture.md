# 架构

## 模块

```
src/bootdev_starters/
├── cli.py         argparse、命令入口、main()
├── config.py      API_ROOT、DEFAULT_COURSE、USER_AGENT
├── http.py        httpx 封装：fetch_json / post_json
├── api.py         公共 API：课程概览、课程、课时、course_lessons()
├── content.py     starter files、README 渲染、视频下载、写盘
├── state.py       .bootdev-current、current 检测、next/prev 导航
├── runners.py     choice/text/shell/interview 运行器与 LLM 调用
└── __main__.py    python -m bootdev_starters
```

依赖方向（箭头表示 import）：

```
cli ──> state ──> runners ──> content ──> http ──> config
 │        │          │           │
 │        └──────────┴──────────>api ──> http
 └───────────────────────────────>api
```

约束：

- `content` 不依赖 `state` / `runners`，保持可单独测试。
- `state` 单向依赖 `runners`（`save_course_lesson` 会触发 `maybe_run_lesson`），反向没有依赖，因此不存在循环导入。
- `api` 只负责取数据，不打印、不写盘。
- `cli` 只做参数解析和命令编排。

## 请求流

```
命令
  → api.<endpoint>()          # 构造 URL
  → http.fetch_json()         # httpx，30s 超时，跟随重定向
  → JSON
  → content / state           # 渲染、写文件、更新 .bootdev-current
```

`post_json()` 只用于 LLM 提供商（OpenAI 兼容 / Anthropic / Ollama），120s 超时。Boot.dev 自身的提交接口尚未接入。

## 为什么用 httpx

- `urllib` 的 `HTTPError`/`URLError` 分支和 header 组装太啰嗦。
- `httpx` 自带 `base_url`、超时、重定向、`raise_for_status()`。
- 测试可用 `httpx.MockTransport`，不启服务器也能覆盖所有 API 分支。
- CLI 只用同步 `Client`，不引入 async 复杂度。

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

`.bootdev-current` 是唯一本地状态，两种历史格式都兼容：

```
<course-slug>\t<chapter-slug>/<lesson-slug>
```

或 JSON：

```json
{"course": "learn-memory-management-c", "lessonUUID": "..."}
```

`state.current_lesson()` 优先读 marker；没有 marker 时用 starter/solution 文件内容与本地文件做相似度匹配（阈值 0.5）。

## 路线图

按顺序：

1. `auth.py`：共享 YAML、OTP 登录、原子写 0600、refresh 锁。
2. `api/private.py`：`/v1/users/me`、进度、`next_cli`、completion feed。
3. `api/submit.py`：`POST /v1/lessons/{uuid}/`，按课型构造 payload。
4. `progress` / `submit` 命令；匿名模式只读、不提交。

进度模型和提交细节见 [progress-model.md](progress-model.md)。
