# bootdev-starters

非官方的 [Boot.dev](https://www.boot.dev) 命令行客户端：浏览课程、下载 starter files（不含答案）、在本地运行课时。

当前版本**无需登录**，只使用 Boot.dev 的公开接口。登录、进度同步和提交功能仍在开发中。

> 本项目与 Boot.dev 官方无关。请遵守 Boot.dev 的服务条款，下载内容仅用于个人学习。

## 安装

需要 Python 3.11+。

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
# 1. 找一门课
bootdev-starters courses python

# 2. 新建学习目录，下载第一个付费课时
mkdir my-course && cd my-course
bootdev-starters init learn-memory-management-c

# 3. 下载下一课时
bootdev-starters next

# 4. 如果这一课是选择题，在本地做
bootdev-starters choice <lesson-uuid>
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

## 命令参考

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
bootdev-starters choice <lesson>
```

逐题作答，最后打印得分。**结果只保存在本地，不会提交到 Boot.dev。**

### `text` — 本地文本题

```bash
bootdev-starters text <lesson>
```

显示题目，接收一次输入，然后提示未提交。仅用于本地练习。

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

所有课型都可以下载 starter files，但只有以下课型能在本地运行：

| 课型 | 本地运行 | 说明 |
|---|---|---|
| `type_choice` | ✅ `choice` | 本地判分，不提交 |
| `type_text_input` | ✅ `text` | 只收集输入，不提交 |
| `type_shell` | ✅ `shell` | 本机 / Docker / Podman / WSL |
| `type_interview_chat` | ✅ `interview` | 需要 LLM |
| `type_cli` | ❌ | 依赖 Boot.dev 云端检查，会提示无法本地完成 |
| `type_github_checks` | ❌ | 同上 |
| `type_code` / `type_code_sql` / `type_code_tests` | ❌ | 可以下载 starter files，暂无本地运行器 |

## 常见问题

**为什么免费课时没有下载？**

免费课时需要在 Boot.dev 网页上完成。命令会打印课程链接后退出。

**为什么提示 “requires Boot.dev cloud checks”？**

`type_cli` 和 `type_github_checks` 依赖 Boot.dev 的服务端校验，目前无法在本地完成或提交。

**`next` 提示 “Could not find the current lesson”？**

当前目录没有 `.bootdev-current`，且本地文件与课时内容匹配度不足。先运行 `init`，或显式传入课程参数。

**Docker 已安装，但我想用本机 bash？**

加 `--runtime native`（仅 Linux）。

**公司网络需要代理？**

httpx 会读取 `HTTP_PROXY` / `HTTPS_PROXY` / `ALL_PROXY` 环境变量。

**会读取我的 Boot.dev 凭据吗？**

当前版本不会。登录和提交功能完成后，会与官方 CLI 共用 `~/.bootdev.yaml`，但不会要求安装官方 CLI。

## 退出码

| 退出码 | 含义 |
|---|---|
| `0` | 成功（包括 `current` 找不到当前课时） |
| `1` | 运行时错误、网络错误、文件冲突、外部命令失败 |

错误信息输出到 stderr，格式为 `error: ...`。

## 开发者文档

- [docs/architecture.md](docs/architecture.md)：模块划分、依赖方向、httpx 选型
- [docs/progress-model.md](docs/progress-model.md)：官方前端进度模型、提交流程、端点与 payload
