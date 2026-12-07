# RoAgent 功能说明｜真实双子智能体验收

本说明源于 RoAgent Chat 的真实 DeepSeek 主智能体及两个子智能体的只读源码调研。内容仅为测试产生的模型报告，不是发行说明或架构权威。

**模型：** deepseek-v4-flash；**来源对话：** `conv_706e11ee5a4149a39f3ac5db92552692`。

## 模型调研报告

我会并行启动两个真实的子智能体，并让它们分别独立读取源码文件。

两个子智能体均已启动，但都因预算耗尽而失败，没有返回任何证据。我随后自己读取源码取证。

## 先把调研过程说清楚

按要求启动了恰好两个子智能体「执行与工具」与「API与Work」，但两者都返回 `budget_exceeded`，且**未提交任何证据**。因此下面的要点由主智能体直接读取源码补齐（`native_chat_loop.py`、`native_chat_tools.py`、`native_chat_team.py`、`api.py`、`work_handoffs.py`）。

### Chat
`NativeChatEngine` 驱动原生循环：模型返回的 `toolCall` 先经 `_tool` 校验（`call_id` 为 1–256 字符、`name` ≤80、`arguments` 必须为 dict），再执行固定注册表工具，结果以 `role="toolResult"` 回填 `messages`；当本轮无调用且 `stopReason=="stop"` 时结束并返回文本。事件包括 `agent.started`、`model.started`、`tool.started`、`tool.completed`。HTTP 入口是 `POST /studio/chat/conversations` 与 `/{conversation_id}/turns`（`ChatTurnRequest`：`request_id` 8–128、`text` ≤12000、`execution_scope` 取 `workspace|local_storage`、`allow_delegation` 默认 `False`），另有 stop 路由、历史查询与 `/studio/chat/config`（`native_chat_protocol_version=1`）。轮次返回 `ChatTurnView`，过程事件另以 `ChatEventView(seq)` 记录。

### Sub
`delegate` 一次最多 2 个任务，子智能体在同一 `workspace` 复用同一个只读 `NativeTools`；子级不再追加 `delegate` 规格，`grandparent` 非空即 `delegation_not_allowed`，`_children` 上限 2，并发用 `ThreadPoolExecutor(max_workers=2)`。其工具集仅 `list_drives`（受 `disk_metadata` 门控）、`inspect_directory`、`read_workspace_file`——**没有写文件、删除或 shell 入口**；模块注释亦写明 “read-only tools. No shell, privilege changes or model-supplied code”。

### Work
`WorkHandoffs` 把 Chat 结论落为操作者提案，注释明确它 “neither starts an agent nor becomes a Runtime ActionTask”。状态机 `prepared → attached → reviewed`（另有 `abandoned`）：`attach` 要求 `terminal_id` 以 `term_` 开头且 worktree 一致；`review` 需 15–1000 字说明与 64 位 `output_sha256`，已审查记录不可覆盖；进程重启时 `reconcile_live_terminals(set())` 把 `attached` 回落为 `prepared` 并保留 `previous_terminal_id`。

### 限制
`_local_terminal_guard` 仅允许回环地址、同源 Origin 与匹配 `x-roagent-terminal-key`；终端需用户显式创建/附着，**Chat 不会自动启动 Work 终端**。预算为 600 秒、16 次模型请求、16 次工具调用、10 万字符输出、单轮 ≤8 个 `toolCall`，超限统一 `budget_exceeded`。读取限定工作区内、上限 32768 字节，凭证名与二进制被拒。**写文件只发生在测试授权后的 Work 环节。**

*调研范围限制：`api.py` 超出单次 32 KiB 读取上限被截断，Work 交接的 HTTP 路由部分未被观察到，该节描述基于 `work_handoffs.py` 本身。*

## 验收范围与限制

- 子智能体仅使用只读工作区工具；本文件由 RoAgent Work 终端在确认交接后写入，不是 Chat 子智能体直接写文件。
- 工具及子代理结果需要按源码与持久回执再次复核。
- 本次确认的子智能体数：2；证据指纹数量：9。
