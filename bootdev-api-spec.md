# Boot.dev API 实测规格（2026-12-10 源码/抓包核实）

> 来源：官方 bootdev CLI（Go）源码 + 前端 bundle 静态分析 + 匿名 API 实测。
> 置信度标注：✅=源码/实测确认，🔶=高置信推测，❓=未知待实测。
> Base：`https://api.boot.dev`；静态资源在 `https://www.boot.dev/_app/...`。

## 0. 课型枚举（✅ 前端注册表 chunk 确认，共 9 种）

| type 值 | lessonData 键 | 执行环境 | 原版 CLI 覆盖 |
|---|---|---|---|
| type_cli ✅ | lessonDataCLI | 本地（官方 CLI 跑检查） | ✅ 桥接官方 CLI |
| type_multiple_choice 🔶（脚本用 type_choice） | lessonDataMultipleChoice | 本地/网页 | ✅ 本地 runner |
| type_text_input 🔶 | lessonDataTextInput | 本地/网页 | ✅ 本地 runner |
| type_shell 🔶 | lessonDataShell | Boot.dev 容器沙箱 | ✅ 本地 runner（docker/wsl） |
| type_interview_chat 🔶 | lessonDataInterviewChat | Boots 服务端 | ✅ 本地 runner（LLM） |
| type_github_checks ✅ | lessonDataGitHubChecks | GitHub（服务端连仓库） | ⚠️ 提示走网站 |
| type_code_sql ❓ | lessonDataCodeSQL | 浏览器 playground | ❌ 未适配 |
| type_code_output ❓ | lessonDataCodeOutput | 浏览器 playground | ❌ 未适配 |
| type_code_tests ❓ | lessonDataCodeTests | 浏览器 playground | ❌ 未适配 |

Code* 课的 type 字符串值为类比猜测；它们用 `POST /v1/compile/{lang}`（body `{"files":{...}}`）在服务端编译，C 相关内容大概率在这三类里（本地环境差异问题对它们不存在）。

## 1. 鉴权（✅ 官方 CLI 源码确认）

- `POST /v1/auth/otp/login`，body `{"otp":"<code>"}` → `{"access_token","refresh_token"}`
  - code 获取：浏览器（任意设备）打开 `https://www.boot.dev/cli/login`，页面显示一次性 code
- `POST /v1/auth/refresh`，header `X-Refresh-Token: <refresh_token>` → 新 token 对（access 会过期，refresh 长期）
- `POST /v1/auth/logout`
- `GET /v1/users/me` → `{"handle": "..."}`
- token 落盘：官方 CLI 用 viper 存 `~/.bootdev.yaml`；**可直接复用该文件里的 token**，不必自己实现登录
- 备选（❓）：从已登录浏览器 devtools 复制 cookie 或 localStorage bearer，API 必然接受其中一种

## 2. 匿名静态接口（✅ 实测，做题不需要登录）

- `GET /v1/static/courses/overview` → 课程列表（uuid/slug/title/slugAliases）
- `GET /v1/static/lessons/{uuid}` → 课全量数据：lessonData*、starterFiles、solutionFiles、
  acceptanceCriteria、选择题 questions[].answers[].answer（✅ 答案就在匿名接口）
- `GET /v1/courses/{course_uuid}` → chapters + lessons（含 type、isFree）

## 3. 进度读取（✅ 端点存在确认；响应字段 ❓ 未细看）

- `GET /v1/users/lessons/{uuid}` → 单课用户状态（免网页进度条：提交前后对比 complete 标志）
- `GET /v1/course_progress_by_lesson/{course_uuid}`
- `GET /v1/lessons/recent_completions`
- `GET /v1/lessons/next_cli` → 服务端按进度返回下一 CLI 课（官方 CLI 自动定位用的）

## 4. 提交（✅ 端点确认：`POST /v1/lessons/{uuid}/`，全部课型共用）

通用包装（✅ 前端 API client 源码）：body = `{...payload, "userTimezone": "<IANA 时区>"}`

| 课型 | payload | 置信度 |
|---|---|---|
| type_cli | `{"CLIResults": [...]}`（逐步骤结果；CLIStepResult 结构见 bootdev CLI 源码 checks/） | ✅ |
| choice | **裸答案数组 spread 成数字键对象**：`{"0": a0, "1": a1, ...}`（choice 卡片发数组、提交处理器 `{...e}` 展开所致，DTsHqNjI.js 确认——没有 answers 包装层） | ✅ |
| text（单空） | `{"input": "<文本>"}`（LessonOrChoice 包装器 `de`） | ✅ |
| text（多空） | `{"inputs": [...]}`（包装器 `he`） | ✅ |
| interview | `{"input": "<消息>"}`（同 de 包装器，非流式）；流式 `{Input}` 是侧边栏 Boots 聊天，与课提交无关 | ✅ |
| shell（本地完成） | `{"shellResults": [...]}`——元素为 CLI 检查 Result 对象（同 CLIResults 项），由本地跑检查产生 | ✅ |
| code / code_tests | `{"input": ..., "files": [{"name","content"}...], "codeLastModAt": <source.codeLastMod>}`（包装器 `ue`） | ✅ |
| code_sql | `{"files": [...], "headings": [...], "rows": [...], "codeLastModAt": ...}`（包装器 `ge`） | ✅ |

所有提交共用外层：`POST /v1/lessons/{uuid}/`，body = `{...课型payload, "contentLastMod": <课payload.lastMod>, "userTimezone": <IANA>}`（qn 处理器确认，contentLastMod 为乐观锁必带）。

提交响应（✅）：`LessonSubmissionEvent {ResultSlug, StructuredErrCLI, XPReward, XPBreakdown}`。
服务端是否校验答案（vs 只记账）：❓ 未知——这是唯一影响 choice/text 实现形态的变量。

## 5. 检查与辅助端点（✅ 存在确认）

- `GET /v1/lessons/{uuid}/checks` → 检查定义全量（✅ CLI 课期望值就在这里；text 课的判分条件也走这里）
- `GET /v1/lessons/{uuid}/shell-checks`、`/shell-state` → shell 课
- `GET /v1/lessons/{uuid}/solution` + solution_views → 看答案消耗 Seer Stone 或该课 XP -100%，`solutionViewedAt` 记账（✅ 前端源码确认）
- `POST /v1/lessons/{uuid}/reset` 单课重置；`/v1/chapters/{uuid}/reset`；`/v1/courses/{uuid}/reset`；`/v1/users/reset_progress` 全量
- `POST /v1/compile/{go,rust,c,...}` body `{"files":{...}}` → 服务端编译（Code* 课）

## 6. 探测模板（Termux 直跑）

```bash
TOKEN=$(jq -r .access_token ~/bootdev-token.json)

# 探测 choice 提交形状（免费课 c825d5c5 = Learn Git Command Syntax）
curl -s -X POST "https://api.boot.dev/v1/lessons/c825d5c5-a3ba-4b1e-816f-0b00e8dc0eb0/" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"answers":["status"],"userTimezone":"Asia/Hong_Kong"}'

# 读单课进度（提交前后各一次，对比 complete 字段）
curl -s "https://api.boot.dev/v1/users/lessons/<uuid>" -H "Authorization: Bearer $TOKEN" | jq .

# 读检查定义（环境差异题的对答案工具）
curl -s "https://api.boot.dev/v1/lessons/<uuid>/checks" -H "Authorization: Bearer $TOKEN" | jq .
```

## 7. 待实测清单（按优先级）

1. choice/text 提交 body 字段名（一发探测见 §6）
2. 服务端对 choice 答案的校验行为（决定「要不要真做题」）
3. interview 流式响应的具体格式（SSE？裸 chunk？）——决定本地 runner 怎么读
4. Code* 课的 type 字符串确切值
5. bootdev 官方二进制在 Termux 的运行方案（android/arm64 自编译或 proot）

## 8. 集成注意

- 前端所有请求带 `Content-Type: application/json`；提交必带 userTimezone
- interview 流式提交与 CLIResults 提交共用 URL，**不能**凭 Content-Type 区分
- 看 solution 有成本（Seer Stone / XP-100%），自动化流程里别顺手拉 solution
- 公开仓边界：匿名层（下载/本地做题/官方 CLI 桥接）可开源；直连提交层私有
