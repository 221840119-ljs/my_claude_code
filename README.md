# culminating-mini-claude

一个运行在终端里的交互式编码 Agent（CLI/TUI，非 Web 服务）。基于 `pydantic-ai` 驱动 DeepSeek 模型，具备文件/命令执行工具、五档权限模式、长期记忆、子 Agent、后台任务、MCP Server 集成与 REPL 斜杠命令等能力。程序名在启动横幅中显示为 `my-claude-code`。

## 功能特性

- 交互式 REPL：常驻输入框，逐节点实时打印模型/工具执行过程。
- 工具集：读写文件、执行命令、任务管理、计划模式、子 Agent 等。
- 权限模式：`default`、`acceptEdits`、`plan`、`auto`、`bypass`，`Shift+Tab` 循环切换。
- 长期记忆：自动提炼、召回与定期合并，按项目隔离存储。
- 后台 job 与监控：空闲时由模型自动汇报任务进展；`/btw` 可临时提问不打断主对话。
- MCP Server：从用户级与项目级两份 JSON 配置加载，工具以 `mcp__<server>__<tool>` 命名。
- Skill 与自定义 Agent：从 `.my-claude-code/skills/`、`.my-claude-code/agents/` 发现。

## 环境要求

- Python ≥ 3.12（见 `.python-version`、`pyproject.toml:9`）
- 一个可用的 DeepSeek API Key

## 安装依赖

推荐用 `uv`（项目带 `uv.lock`，依赖已完整锁定）：

```powershell
cd d:\agent\culminate_mini_claude
uv sync
```

或用 `pip`：

```powershell
cd d:\agent\culminate_mini_claude
pip install -r requirements.txt
pip install -e .        # 生成 culminate-mini-claude 控制台命令
```

核心依赖（`pyproject.toml:10-15`）：`prompt-toolkit>=3.0.53`、`pydantic-ai>=2.81.0`、`questionary>=2.1.1`、`rich>=15.0.0`。其中 `mcp_servers.py` 还依赖 `pydantic-ai` 的 `mcp` extra 传递引入的 `fastmcp-slim`，`uv sync` 会自动安装。

## 配置说明

### 环境变量（完整清单，共 2 个）

| 变量 | 是否必填 | 默认值 | 读取位置 | 说明 |
| --- | --- | --- | --- | --- |
| `DEEPSEEK_API_KEY` | 必填 | 无 | `agent/model.py:12` | 未设置时在 import 阶段直接抛 `RuntimeError("请先设置环境变量 DEEPSEEK_API_KEY")`（`agent/model.py:13-14`），程序无法启动。 |
| `MODEL` | 可选 | `deepseek-flash` | `agent/model.py:16` | 模型名，可通过环境变量覆盖。 |

### API Key 的工作方式

API Key **不是写死在代码里的**，而是从本地环境变量 `DEEPSEEK_API_KEY` 读取一次，作为模块级常量 `API_KEY`，再被各处以同一种方式使用：

```python
# agent/model.py:11-22
API_KEY = os.environ.get("DEEPSEEK_API_KEY")
if not API_KEY:
    raise RuntimeError("请先设置环境变量 DEEPSEEK_API_KEY")

MODEL_NAME = os.environ.get("MODEL", "deepseek-flash")
BASE_URL = "https://api.deepseek.com"

model = OpenAIChatModel(
    MODEL_NAME,
    provider=DeepSeekProvider(api_key=API_KEY),
)
```

**常规做法：只需设置环境变量，无需改代码。**

```powershell
# 仅当前 PowerShell 会话有效
$env:DEEPSEEK_API_KEY = "sk-你的key"

# 永久写入用户级环境变量（重开终端后生效）
[Environment]::SetEnvironmentVariable("DEEPSEEK_API_KEY", "sk-你的key", "User")
```

POSIX / macOS / Linux：

```bash
export DEEPSEEK_API_KEY="sk-你的key"          # 必填
export MODEL="deepseek-chat"                   # 可选，覆盖默认模型
```

### 写出了 `api_key` 的所有位置（共 3 处）

如果需要改用其他密钥来源（例如写死、改读其他变量名或接入其他服务），需要修改以下全部位置；它们都引用同一个 `API_KEY` 常量，改一处常量即可全局生效，但下面三处是实际把密钥传给 SDK 的调用点，请一并核对：

| # | 文件与行号 | 代码 | 说明 |
| --- | --- | --- | --- |
| 1 | `agent/model.py:21` | `provider=DeepSeekProvider(api_key=API_KEY)` | 主 Agent 模型（`agent/core.py`、`subagents.py`、`compact.py` 复用该 model 对象）。 |
| 2 | `classifier.py:14` | `_client = AsyncOpenAI(api_key=API_KEY, base_url=BASE_URL)` | `auto` 权限模式的安全分类器，独立发起请求，不经过 Agent 框架。 |
| 3 | `memory/recall.py:16` | `_client = AsyncOpenAI(api_key=API_KEY, base_url=BASE_URL)` | 记忆召回客户端，独立发起请求。 |

密钥的**唯一定义处**是 `agent/model.py:12`（从 `DEEPSEEK_API_KEY` 读取）；`classifier.py:11` 和 `memory/recall.py:10` 通过 `from agent.model import API_KEY, BASE_URL, MODEL_NAME` 导入它。因此：

- 只换密钥值 → 改环境变量即可。
- 换环境变量名 → 改 `agent/model.py:12` 的 `os.environ.get(...)`。
- 改为硬编码密钥 → 把 `agent/model.py:11-14` 替换为直接赋值，上述三处无需再改。

> 安全提示：仓库内没有硬编码密钥，也没有 `.env` 文件；请勿把真实 Key 提交进版本库。若要使用 `.env`，本项目未内置加载逻辑，需自行引入 `python-dotenv` 并在 `agent/model.py` 顶部加载。

### 其他配置项

| 配置 | 位置 | 说明 |
| --- | --- | --- |
| 模型名 | `agent/model.py:16` | `MODEL` 环境变量，默认 `deepseek-flash`；`classifier.py:16`、`memory/recall.py:18` 沿用该值。 |
| 接口地址 | `agent/model.py:17` | `BASE_URL = "https://api.deepseek.com"`，硬编码，无环境变量覆盖。 |
| 数据根目录 | `paths.py:5-6` | `APP_DATA_DIR = 项目根目录 / ".my-claude-code"`，启动时自动创建（`main.py:147`）。会话、任务、记忆、job、MCP 日志、剪贴板等均在其下。 |
| MCP 用户级配置 | `mcp_servers.py:15` | `.my-claude-code/mcp.json` |
| MCP 项目级配置 | `mcp_servers.py:16` | 项目根目录 `.mcp.json`，同名时项目级优先；当前两者均为 `{"mcpServers": {}}`。 |
| MCP 日志目录 | `mcp_servers.py:18` | `.my-claude-code/mcp-logs/` |
| Skill 目录 | `skills.py:13-14` | 用户级 `.my-claude-code/skills/`，项目级 `.my-claude-code/skills/` |
| 自定义 Agent | `subagents.py:287` | `.my-claude-code/agents/` |
| 项目指令文件 | `agent/core.py:72-82` | 工作目录下的 `AGENTS.md`，作为 system prompt 载入。 |
| 上下文压缩阈值 | `compact.py:19-29` | `CONTEXT_WINDOW=131072`、`COMPACT_OUTPUT_RESERVE=20000`、`AUTO_COMPACT_BUFFER=10000` 等。 |
| 请求上限 | `main.py:115` | `UsageLimits(request_limit=None)`，移除了 pydantic-ai 默认每轮 50 次请求的限制。 |
| 工具输出上限 | `agent/tools/file.py:20` | `DEFAULT_MAX_LINES=2000`。 |

MCP 配置格式示例（写入 `.mcp.json` 或 `.my-claude-code/mcp.json`）：

```json
{
  "mcpServers": {
    "my-server": {
      "command": "uvx",
      "args": ["some-mcp-server"],
      "env": { "SOME_VAR": "value" },
      "cwd": ".",
      "headers": {}
    },
    "remote-server": { "url": "https://example.com/mcp" }
  }
}
```

## 启动方式

项目是终端交互程序，**没有 Web 服务、端口或数据库**。启动前请先设置 `DEEPSEEK_API_KEY`。

方式一：安装为控制台命令（推荐）

```powershell
uv sync
$env:DEEPSEEK_API_KEY = "sk-你的key"
culminate-mini-claude
```

控制台命令在 `pyproject.toml:17-18` 声明，入口为 `src/culminate_mini_claude/__init__.py:4-11` 的 `main()`。

方式二：直接运行主脚本（在项目根目录执行）

```powershell
cd d:\agent\culminate_mini_claude
$env:DEEPSEEK_API_KEY = "sk-你的key"
python main.py
```

入口为 `main.py:145` 的 `async def main()`，由 `main.py:269-273` 的 `asyncio.run(main())` 拉起。

方式三：编程式调用

```powershell
python -c "import asyncio, main; asyncio.run(main.main())"
```

构建分发包：`uv build`（构建后端为 `uv_build`，见 `pyproject.toml:20-22`）。

启动流程：生成会话 ID → 创建 `.my-claude-code` 与记忆目录 → 初始化任务/文件历史/Job 注册表 → 打印横幅 → 加载自定义 Agent 与 Skill → 连接 MCP Server → 进入常驻 REPL。

## 基本使用

- 直接输入自然语言与 Agent 对话；`@路径` 可引用文件（文本注入历史，图片转为图片附件）。
- 斜杠命令（`/help` 查看）：`new`（新会话）、`resume`（恢复会话）、`rewind`（回退检查点）、`compact`（压缩上下文）、`status`（会话状态）、`btw`（临时提问）、`subtask`（fork 后台分身）、`jobs`（后台任务）、`agents`（子 Agent 类型）、`mcp`（MCP 状态）、`memory`（长期记忆）、`dream`（整理合并记忆）、`api-detail`（最近一轮 API 调用详情）、`exit`（退出）。
- 权限模式：`Shift+Tab` 在 `default → acceptEdits → plan → auto → bypass` 间循环；`auto` 模式由旁路 LLM 分类器判断是否放行工具调用，出错时按拦截处理并回退人工审批。
- 中断：运行中按 `ESC` 或 `Ctrl+C` 可打断；`Ctrl+D` / `exit` 退出。
- 数据持久化：会话 JSONL 位于 `.my-claude-code/projects/` 下，记忆位于各会话的 `memory/` 目录，后台任务位于 `.my-claude-code/jobs/`。

## 项目结构

```text
.
├── main.py                 # 应用主入口：REPL、Agent 循环、命令分发
├── agent/                  # Agent 装配、模型配置、hooks、工具集
│   ├── model.py            # API Key / 模型名 / BASE_URL 的唯一配置处
│   ├── core.py             # Agent 与 system prompt
│   └── tools/              # 文件、Shell、任务、计划、子 Agent 等工具
├── memory/                 # 长期记忆存储、召回、后台提炼
├── ui/                     # 斜杠命令、输入组件、渲染
├── classifier.py           # auto 模式安全分类器
├── compact.py              # 上下文压缩
├── permissions.py          # 五种权限模式
├── mcp_servers.py          # MCP 配置加载与连接
├── skills.py               # Skill 发现
├── subagents.py            # 子 Agent 定义与调度
├── background_jobs.py      # 后台任务注册表
├── paths.py                # 数据目录常量
├── pyproject.toml          # 项目元数据、依赖、控制台命令
├── requirements.txt        # pip 依赖清单
└── uv.lock                 # uv 完整锁定文件
```

## 常见问题

- **启动报 `RuntimeError: 请先设置环境变量 DEEPSEEK_API_KEY`**：说明未设置环境变量，按上文方式设置后重试。该检查发生在 import 阶段，任何启动方式都会触发。
- **想换 API Key 但不想改代码**：只需重设 `DEEPSEEK_API_KEY` 环境变量并重启程序。
- **依赖安装**：优先 `uv sync`；若用 pip，执行 `pip install -r requirements.txt && pip install -e .`，注意仍需 Python ≥ 3.12。
- **测试**：当前仓库没有测试目录或测试依赖，暂无项目定义的测试命令。

## 许可证

未在项目中声明。
