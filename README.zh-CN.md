# bootdev-starters

[English](README.md) | **简体中文**

非官方的 [Boot.dev](https://www.boot.dev) 命令行客户端：浏览课程、下载 starter files（不含答案）、在本地运行课时。

**匿名模式**只使用公开接口，可以浏览课程、下载 starter files、在本地练习；**登录后**还能读取课程进度、把完成的课时提交到 Boot.dev。登录凭据与官方 CLI 共用同一份配置文件，但不需要安装官方 CLI。

> 本项目与 Boot.dev 官方无关。请遵守 Boot.dev 的服务条款，下载内容仅用于个人学习。

## 安装

需要 Python 3.11+。3.11 是能覆盖本项目所用语法和标准库的最低版本，开发环境使用 3.12；代码没有使用 3.12+ 的专属特性，因此保留更宽的系统兼容性。

**方式一：PyPI（推荐）**

```bash
uv tool install bootdev-starters
# 或
pip install bootdev-starters
bootdev-starters --help
```

**方式二：uv（从仓库安装）**

```bash
git clone https://github.com/YuenSzeHong/bootdev-starters.git
cd bootdev-starters
uv tool install .
bootdev-starters --help
```

开发时也可以不安装，直接在仓库里运行：

```bash
uv sync
uv run bootdev-starters --help
```

**方式三：pip / pipx（从仓库安装）**

```bash
pip install .
# 或
pipx install .
```

**方式四：仓库内直接执行（无需安装）**

```bash
./bootdev-starters --help
```

## 快速开始

```bash
# 0. 可选：登录（不登录也能下载和本地练习）
bootdev-starters login

# 1. 找一门课
bootdev-starters courses python

# 2. 新建学习目录，下载第一个课时
mkdir my-course && cd my-course
bootdev-starters init learn-memory-management-c

# 3. 下载下一课时
bootdev-starters next

# 4. 如果这一课是选择题，在本地做；--submit 会同时提交
bootdev-starters choice <lesson-uuid> --submit

# 5. 代码课：先检查环境，再本地运行；--submit 通过后提交
bootdev-starters doctor <lesson-uuid> --directory .
bootdev-starters run <lesson-uuid> --directory . --submit

# 6. 查看 Boot.dev 上的课程进度
bootdev-starters progress
```

`init`、`next`、`prev`、`refetch` 会在当前目录写入 `.bootdev-current`，后续命令会自动识别课程和当前课时。

## 课程和课时标识

大多数命令都接受以下任意一种写法：

| 类型 | 示例 |
|---|---|
| UUID | `8926592f-99b6-4398-a02f-f52e20677f64` |
| slug | `learn-memory-management-c` |
| URL | `https://www.boot.dev/courses/learn-memory-management-c` |
| 课时 URL | `https://www.boot.dev/lessons/<lesson-uuid>` |

省略课程参数时，默认使用 **Learn Memory Management in C**（`learn-memory-management-c`）。

## 全局选项

全局选项必须写在子命令**前面**：

```bash
bootdev-starters --anonymous progress
bootdev-starters --config ./test-config.yaml status
```

| 选项 | 说明 |
|---|---|
| `--config PATH` | 指定配置文件；优先级高于 `BOOTDEV_CONFIG` 和默认路径 |
| `--anonymous` | 忽略已保存的凭据，所有请求都走匿名公开接口 |
| `--no-submit` | 禁止任何提交；`choice`/`text` 的 `--submit` 和 `submit` 命令都会被拒绝 |

`--no-submit` 适合只想本地练习、担心误写进度的场景。`submit --dry-run` 不受它影响。

## 命令参考

### `login` — 登录

```bash
bootdev-starters login            # 交互式粘贴登录码
bootdev-starters login <code>     # 直接传入登录码（适合脚本）
```

1. 打开终端提示的地址（默认 <https://boot.dev/cli/login>），用 Boot.dev 账号登录。
2. 页面会显示一个一次性登录码，复制并粘贴到终端。
3. 登录成功后，access token、refresh token 和刷新时间会写入配置文件。

登录码只用于换取 token；密码不会经过本客户端。凭据文件权限为 `0600`，并与官方 CLI 共用同一份 YAML。

### `logout` — 登出

```bash
bootdev-starters logout
```

先尽力调用服务端登出接口，然后清空本地的 `access_token`、`refresh_token` 和 `last_refresh`。即使网络不可用，本地凭据也会被清除。

### `status` — 查看登录状态

```bash
bootdev-starters status
bootdev-starters status --json
```

显示当前模式（`authenticated` / `anonymous`）、配置文件路径、账号 handle。token 过期时会提示重新登录。

### `progress` — 查看课程进度

```bash
bootdev-starters progress                    # 当前课程
bootdev-starters progress <course>           # 指定课程
bootdev-starters progress --json             # 原始进度 JSON
bootdev-starters progress --feed --limit 10  # 最近完成记录
```

输出包含必修课时的完成数、百分比、下一个未完成课时，以及每章的完成情况。`--feed` 显示最近完成课时的用户、课程和事件 UUID。

进度只统计 `isRequired` 的课时；`isComplete` 且未 `isReset` 才算完成。

### `submit` — 提交课时

```bash
bootdev-starters submit [lesson] [options]
```

省略 `lesson` 时，使用当前目录的 `.bootdev-current` 或本地文件匹配结果。

| 选项 | 说明 |
|---|---|
| `-a, --answer VALUE` | 选择题答案，可重复；支持选项序号（`2`）或完整答案文本 |
| `--input TEXT` | 文本题、面试题的回答；代码题的附加输入 |
| `--input-file FILE` | 从文件读取回答 |
| `--directory DIR` | 代码题读取文件的目录，默认 `.` |
| `--repo URL` / `--input URL` | GitHub checks 课的仓库地址；省略时交互提示或读 stdin |
| `--command CMD` | shell 课要执行的命令，可重复 |
| `--image IMAGE` | shell 课容器镜像，默认 `ubuntu:24.04` |
| `--runtime` | shell 课运行环境：`auto` / `native` / `docker` / `podman` / `wsl` |
| `--dry-run` | 只打印将发送的 JSON，不发请求；无需登录 |

示例：

```bash
# 选择题：按题目顺序传入答案
bootdev-starters submit <lesson> -a 2 -a "for loop"

# 文本题：直接传回答，或从 stdin 读取
bootdev-starters submit <lesson> --input "A mutex guards shared state."

# 代码题：读取当前目录的 starter files
bootdev-starters submit <lesson> --directory .

# 先检查请求体
bootdev-starters submit <lesson> -a 1 --dry-run
```

支持的课型：

- `type_choice`：提交 `{"inputs": [...]}`。
- `type_text_input` / `type_interview_chat`：提交 `{"input": "..."}`。
- `type_code` / `type_code_tests`：提交文件内容、`codeLastModAt` 和 `input`（本地运行捕获的输出）。
- `type_shell`：把 `--command` 的结果整理成 `{"shellResults": [...]}`。
- `type_code_sql`：执行本地 SQL 后提交 `{"files", "headings", "rows", "codeLastModAt"}`。
- `type_github_checks`：提交 `{"input": "<repo URL>"}`，仓库检查由服务端完成。
- `type_cli`：桥接官方 CLI，执行 `bootdev submit <lesson-uuid>`；未安装官方 CLI 时会给出安装提示。

代码题只提交课时定义的 starter files：按文件名读取 `--directory` 下的文件，缺失时回退到 starter 内容；不会扫描额外创建的文件。

提交成功时返回 `resultSlug: success`；`failure` 或 `system-error` 会以退出码 `1` 结束。`noop` 表示服务端没有产生新的完成记录（例如重复提交）。

### `courses` — 列出课程

```bash
bootdev-starters courses            # 全部课程
bootdev-starters courses python     # 按 slug/title 过滤
```

输出三列：`slug`、`uuid`、`title`。

### `list` — 列出课时

```bash
bootdev-starters list [course]
```

输出 `chapter/lesson-slug`、课时 UUID、标题。下载单个课时时可以直接复制 UUID。

### `lesson` — 下载单个课时的 starter files

```bash
bootdev-starters lesson <lesson> [-o DIR] [--force] [--include-readme] [--run]
```

| 参数 | 说明 |
|---|---|
| `-o, --output DIR` | 输出目录，默认 `starter-files/<lesson-slug>` |
| `--force` | 覆盖已存在的文件 |
| `--include-readme` | 同时写入 `README.md`（作业说明），并下载其中引用的 mp4 |
| `--run` | 下载后直接运行支持的课型，不再询问 |

免费课时也可以正常下载、本地运行和提交；免费与否只影响 Boot.dev 是否允许记录进度，客户端不会拦截。

### `course` — 下载整门课

```bash
bootdev-starters course [course] [-o DIR] [--force] [--include-readme]
```

目录结构：

```
starter-files/<course-slug>/<chapter-slug>/<lesson-slug>/
```

整门课的所有课时都会被下载，包括免费课时。

### `init` — 初始化学习目录

```bash
bootdev-starters init [course] [directory] [-o DIR] [--force] [--run] [--include-readme]
```

下载课程中的**第一个课时**到指定目录（默认当前目录），并写入 `.bootdev-current`。

### `next` / `prev` / `refetch` — 导航

```bash
bootdev-starters next    [course] [directory] [--include-readme] [--run]
bootdev-starters prev    [course] [directory] [--include-readme] [--run]
bootdev-starters refetch [course] [directory] [--include-readme] [--run]
```

- `next`：下一个课时；所有课时都走完时打印课程完成提示
- `prev`：上一个课时
- `refetch`：重新下载当前课时，并重置 `.bootdev-current`

这三个命令会**强制覆盖**目标文件（等同于 `--force`）。

### `current` — 查看当前课时

```bash
bootdev-starters current [course] --directory DIR
```

优先读取 `.bootdev-current`；没有 marker 时，会用本地文件与 starter/solution 内容做相似度匹配（≥ 0.5 视为命中）。找不到时静默退出（退出码 0）。

### `choice` — 本地选择题

```bash
bootdev-starters choice <lesson> [--submit]
```

逐题作答，最后打印得分。未登录时结果只保存在本地；登录后若在交互式终端运行，结束时会询问是否提交。`--submit` 跳过询问直接提交；显式要求提交但未登录（或带了 `--no-submit`）时会报错并以退出码 `1` 结束。

### `text` — 本地文本题

```bash
bootdev-starters text <lesson> [--submit]
```

显示题目并接收一次输入。未登录时仅用于本地练习；登录后会询问是否提交，`--submit` 跳过询问。显式提交失败时退出码为 `1`。

### `doctor` — 检查本地环境

```bash
bootdev-starters doctor <lesson> [--directory DIR] [--json]
```

检查这一课在本地需要的文件和工具：starter files、语言工具链（Python / Go / TypeScript / C / Rust）、测试运行器（pytest、tsc、Bun、`go`、`clang`/`cc`），以及 SQL 课使用的 Boot.dev SQL API。GitHub checks 课会提示准备仓库 URL。

只做检查，不修改文件，也不会提交。`--json` 输出机器可读结果。

### `run` — 本地运行代码课

```bash
bootdev-starters run <lesson> [--directory DIR] [--all] [--submit] [--dry-run]
```

| 参数 | 说明 |
|---|---|
| `--directory DIR` | 本地课时目录，默认 `.` |
| `--all` | 连 submit-only 用例一起跑（等价于网页上点 Submit 时跑的用例） |
| `--submit` | 本地通过后提交；也会跑 submit-only 用例 |
| `--repo URL` / `--input URL` | GitHub checks 课的仓库地址 |
| `--command CMD` | shell 课要执行的命令，可重复 |
| `--dry-run` | 只打印将发送的提交 JSON |

各课型的行为：

- `type_code`：运行入口文件，把 stdout 与课时期望输出逐行比较。
- `type_code_tests`：默认只跑 run cases；`--all` 或 `--submit` 才跑 submit cases。
- `type_code_sql`：调用 Boot.dev SQL API 执行本地 SQL 文件并打印结果。
- `type_github_checks`：收集仓库 URL 后交给服务端检查；没传 `--repo`/`--input` 时，真终端会直接询问，管道会读 stdin。
- `type_shell`：用 `--command` 给出的命令在本机 bash 或容器里执行，并按课时检查项匹配。
- `type_cli`：桥接官方 `bootdev run`，不重写云端检查。

测试类课时在临时副本里运行，并自动注入隐藏的 harness 文件（如 `unit_test.ts`、`munit.h`），不会改动本地文件。Go 课时如果缺少 `go.mod` 会自动补一个临时的；TypeScript 课时会先跑一次 `tsc --noEmit`。

本地通过不等于服务端一定通过：部分课程会在提交时追加隐藏用例。

### `shell` — 运行 shell 课时

```bash
bootdev-starters shell <lesson> \
  [--directory DIR] [--command CMD] [--run-init] \
  [--image IMAGE] [--runtime auto|native|docker|podman|wsl] [--install-wsl]
```

| 参数 | 说明 |
|---|---|
| `--directory DIR` | 本地工作目录，默认当前目录 |
| `--command CMD` | 只运行一条命令，不进入交互式 shell |
| `--run-init` | 先执行课时定义的 `initCommands` |
| `--image IMAGE` | Docker/Podman 镜像，默认 `ubuntu:24.04` |
| `--runtime` | 运行环境，默认 `auto` |
| `--install-wsl` | Windows 上未找到 Linux 环境时自动安装 WSL2 |

`--runtime auto` 的选择顺序：

1. Linux → 本机 bash
2. 有 `docker` → Docker
3. 有 `podman` → Podman
4. Windows 且有 `wsl.exe` → WSL
5. Windows 且都没有 → 询问是否 `wsl --install`

Docker/Podman 会把当前目录挂载到容器内的 `/home/user`。如果想在 Linux 上强制用容器，传 `--runtime docker`。

`--submit` 会把每条 `--command` 的执行结果整理成 `shellResults` 提交；每个 `--command` 对应课时里的一条检查。不传 `--submit` 时只做本地匹配。

### `interview` — 模拟面试课

```bash
bootdev-starters interview <lesson> \
  [--llm-command CMD] \
  [--llm-provider auto|command|openai|anthropic|ollama] \
  [--llm-model MODEL] [--llm-base-url URL]
```

默认 `auto` 的提供商选择：

1. 指定了 `--llm-command` → 用自定义命令
2. 设置了 `OPENAI_API_KEY` → OpenAI 兼容接口
3. 设置了 `ANTHROPIC_API_KEY` → Anthropic
4. 都没有 → 打印提示并退出（不发起对话）

Ollama 需要显式指定：`--llm-provider ollama`，默认地址 `http://localhost:11434`。

本地 OpenAI 兼容服务（`localhost` / `127.0.0.1` / `[::1]`）可以不设置 API key。对话中输入 `/quit` 退出。

## 本地文件与状态

### 目录布局

```
.
├── .bootdev-current          # 当前课程/课时（由 init/next/prev/refetch 写入）
├── starter-files/            # lesson/course 的默认下载位置
│   └── <course-slug>/
│       └── <chapter-slug>/
│           └── <lesson-slug>/
└── README.md                 # --include-readme 时生成
```

### `.bootdev-current`

制表符分隔的纯文本：

```
<course-slug>\t<chapter-slug>/<lesson-slug>
```

也兼容旧的 JSON 格式（`lessonUUID` 或 `lesson` 字段）。

### README 和视频

`--include-readme` 会：

- 把课时说明渲染成 `README.md`
- 把 README 中引用的 `.mp4` 下载到同目录，并改写为本地相对路径
- 如果目标文件已存在且没有 `--force`，会拒绝覆盖

### 覆盖规则

| 命令 | 默认行为 |
|---|---|
| `lesson` / `course` | 已存在则报错，需要 `--force` |
| `init` | 已存在则报错，需要 `--force` |
| `next` / `prev` / `refetch` | 直接覆盖 |

## 课型支持

所有课型都可以下载 starter files。本地运行和提交的支持情况：

| 课型 | 本地运行 | 提交 | 说明 |
|---|---|---|---|
| `type_choice` | ✅ `choice` | ✅ `submit` / `choice --submit` | 本地判分后提交答案 |
| `type_text_input` | ✅ `text` | ✅ `submit` / `text --submit` | 提交单段文本 |
| `type_interview_chat` | ✅ `interview` | ✅ `submit --input` | 本地面试需要 LLM；提交最终回答 |
| `type_shell` | ✅ `shell` | ✅ `shell --submit` / `submit --command` | 提交逐条 `shellResults` |
| `type_cli` | 官方 CLI | ✅ 桥接 | 执行 `bootdev submit <lesson-uuid>` |
| `type_code` | ✅ `run` | ✅ `run --submit` / `submit` | 运行入口并比较期望输出 |
| `type_code_tests` | ✅ `run` | ✅ `run --submit` / `submit` | 支持 Python / Go / TypeScript / JavaScript / C / Rust |
| `type_code_sql` | ✅ `run` | ✅ `run --submit` / `submit` | 通过 Boot.dev SQL API 执行 |
| `type_github_checks` | URL 收集 | ✅ `submit --repo` | 仓库检查由服务端完成 |

`type_code_tests` 的本地运行细节：

| 语言 | 运行器 | 默认用例 | `--all` / `--submit` |
|---|---|---|---|
| Python | pytest | 跳过 `pytest.mark.submit` | 包含 submit 用例 |
| Go | `go test` | `withSubmit=false` | `withSubmit=true` |
| TypeScript | Bun / tsx + `tsc --noEmit` | `withSubmit=false` | `withSubmit=true` |
| JavaScript | Bun / node | `withSubmit=false` | `withSubmit=true` |
| C | clang / cc | 只编译 RUN 用例 | 通过 `BOOTDEV_SUBMIT=1` 跑 SUBMIT 用例 |
| Rust | cargo test / rustc --test | 全部 | 全部 |

## 常见问题

**免费课时会怎样？**

免费课时的 starter files 也能下载、本地运行和提交，客户端不会因为 `isFree` 拦截。能否记入 Boot.dev 进度由账号权限决定：免费课时通常可以直接记录，付费课时需要会员；没有权限时服务端会拒绝，客户端会把结果原样显示出来。

**为什么 `type_cli` 提示需要官方 CLI？**

`type_cli` 的检查逻辑（跑命令、比对输出）在官方 CLI 里。本客户端不重写这套检查：`run` 会执行 `bootdev run <lesson-uuid>`，`submit` 会执行 `bootdev submit <lesson-uuid>`。`type_github_checks` 现在可以直接提交仓库 URL，GitHub 检查由 Boot.dev 服务端完成。

**`next` 提示 “Could not find the current lesson”？**

当前目录没有 `.bootdev-current`，且本地文件与课时内容匹配度不足。先运行 `init`，或显式传入课程参数。

**Docker 已安装，但 `auto` 用了本机 bash？**

Linux 上 `auto` 优先用本机 bash；要用容器加 `--runtime docker`。macOS / Windows 上 `auto` 会优先找 Docker / Podman / WSL。

**公司网络需要代理？**

httpx 会读取 `HTTP_PROXY` / `HTTPS_PROXY` / `ALL_PROXY` 环境变量。

**会读取我的 Boot.dev 凭据吗？**

只有登录、读取进度和提交时会读取。匿名命令不会附带 token；加 `--anonymous` 可以强制忽略已保存的凭据。凭据与官方 CLI 共用同一份配置文件，但不需要安装官方 CLI。

**配置文件在哪里？**

查找顺序：

1. `--config PATH`
2. `BOOTDEV_CONFIG`
3. `$XDG_CONFIG_HOME/bootdev/config.yaml`
4. `~/.config/bootdev/config.yaml`
5. `~/.bootdev.yaml`

都没有时，会创建 `$XDG_CONFIG_HOME/bootdev/config.yaml`（设置了 XDG 时）或 `~/.bootdev.yaml`。文件以 `0600` 原子写入，未知键（例如官方的 `color`）会保留。

## 退出码

| 退出码 | 含义 |
|---|---|
| `0` | 成功（包括 `current` 找不到当前课时、提交结果为 `noop`） |
| `1` | 运行时错误、网络错误、文件冲突、外部命令失败、提交结果为 `failure`/`system-error` |

错误信息输出到 stderr，格式为 `error: ...`。

## 开发

```bash
uv sync
uv run ruff check src tests
uv run ty check src tests
uv run python -m unittest discover -s tests
```

`ruff` 负责 lint，`ty` 负责类型检查。提交前建议三条都跑一遍。

## 开发者文档

- [docs/architecture.zh-CN.md](docs/architecture.zh-CN.md)：模块划分、依赖方向、认证/刷新流程、httpx 选型
- [docs/progress-model.zh-CN.md](docs/progress-model.zh-CN.md)：官方前端进度模型、提交流程、端点与 payload
