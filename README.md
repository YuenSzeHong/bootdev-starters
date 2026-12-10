# bootdev-starters

非官方的 [Boot.dev](https://www.boot.dev) 命令行客户端：浏览课程、下载 starter files（不含答案）、在本地运行课时。

**匿名模式**只使用公开接口，可以浏览课程、下载 starter files、在本地练习；**登录后**还能读取课程进度、把完成的课时提交到 Boot.dev。登录凭据与官方 CLI 共用同一份配置文件，但不需要安装官方 CLI。

> 本项目与 Boot.dev 官方无关。请遵守 Boot.dev 的服务条款，下载内容仅用于个人学习。

## 安装

需要 Python 3.11+。3.11 是能覆盖本项目所用语法和标准库的最低版本，开发环境使用 3.12；代码没有使用 3.12+ 的专属特性，因此保留更宽的系统兼容性。

**方式一：uv（推荐）**

```bash
git clone <repo-url> bootdev-starters
cd bootdev-starters
uv tool install .
bootdev-starters --help
```

开发时也可以不安装，直接在仓库里运行：

```bash
uv sync
uv run bootdev-starters --help
```

**方式二：pip / pipx**

```bash
pip install .
# 或
pipx install .
```

**方式三：仓库内直接执行（无需安装）**

```bash
./bootdev-starters --help
```

## 快速开始

```bash
# 0. 可选：登录（不登录也能下载和本地练习）
bootdev-starters login

# 1. 找一门课
bootdev-starters courses python

# 2. 新建学习目录，下载第一个付费课时
mkdir my-course && cd my-course
bootdev-starters init learn-memory-management-c

# 3. 下载下一课时
bootdev-starters next

# 4. 如果这一课是选择题，在本地做；--submit 会同时提交
bootdev-starters choice <lesson-uuid> --submit

# 5. 查看 Boot.dev 上的课程进度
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
- `type_code` / `type_code_tests`：提交文件内容、`codeLastModAt` 和可选的 `input`。
- `type_cli`：桥接官方 CLI，执行 `bootdev submit <lesson-uuid>`；未安装官方 CLI 时会给出安装提示。

代码题只提交课时定义的 starter files：按文件名读取 `--directory` 下的文件，缺失时回退到 starter 内容；不会扫描额外创建的文件。

`type_shell`、`type_code_sql`、`type_github_checks` 需要的编辑器/终端状态目前无法可靠重建，会明确报错，不会发送不完整的提交。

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

免费课时不会下载，只打印 Boot.dev 上的课程链接。

### `course` — 下载整门课

```bash
bootdev-starters course [course] [-o DIR] [--force] [--include-readme]
```

目录结构：

```
starter-files/<course-slug>/<chapter-slug>/<lesson-slug>/
```

免费课时会被跳过。

### `init` — 初始化学习目录

```bash
bootdev-starters init [course] [directory] [-o DIR] [--force] [--run] [--include-readme]
```

下载课程中**第一个付费课时**到指定目录（默认当前目录），并写入 `.bootdev-current`。

### `next` / `prev` / `refetch` — 导航

```bash
bootdev-starters next    [course] [directory] [--include-readme] [--run]
bootdev-starters prev    [course] [directory] [--include-readme] [--run]
bootdev-starters refetch [course] [directory] [--include-readme] [--run]
```

- `next`：下一个付费课时；所有课时都走完时打印课程完成提示，若后面只剩免费课时则提示没有下一个付费课时
- `prev`：上一个付费课时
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

1. 有 `docker` → Docker
2. 有 `podman` → Podman
3. Linux → 本机 bash
4. Windows 且有 `wsl.exe` → WSL
5. Windows 且都没有 → 询问是否 `wsl --install`

Docker/Podman 会把当前目录挂载到容器内的 `/home/user`。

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
| `type_shell` | ✅ `shell` | ❌ | 提交需要逐条 `shellResults`，暂不支持 |
| `type_cli` | 官方 CLI | ✅ 桥接 | 执行 `bootdev submit <lesson-uuid>` |
| `type_code` / `type_code_tests` | ❌ | ✅ `submit` | 读取本地 starter files 后提交 |
| `type_code_sql` | ❌ | ❌ | 需要浏览器表格编辑器的 `headings`/`rows` |
| `type_github_checks` | ❌ | ❌ | 需要 GitHub 仓库检查 |

## 常见问题

**为什么免费课时没有下载？**

免费课时需要在 Boot.dev 网页上完成。命令会打印课程链接后退出。

**为什么 `type_cli` 提示需要官方 CLI？**

`type_cli` 的检查逻辑（跑命令、比对输出）在官方 CLI 里。本客户端不重写这套检查，而是把提交桥接给 `bootdev submit <lesson-uuid>`；运行课时也建议用官方 `bootdev run`。`type_github_checks` 则需要 GitHub 仓库检查，只能在 Boot.dev 网页完成。

**`next` 提示 “Could not find the current lesson”？**

当前目录没有 `.bootdev-current`，且本地文件与课时内容匹配度不足。先运行 `init`，或显式传入课程参数。

**Docker 已安装，但我想用本机 bash？**

加 `--runtime native`（仅 Linux）。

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

- [docs/architecture.md](docs/architecture.md)：模块划分、依赖方向、认证/刷新流程、httpx 选型
- [docs/progress-model.md](docs/progress-model.md)：官方前端进度模型、提交流程、端点与 payload
