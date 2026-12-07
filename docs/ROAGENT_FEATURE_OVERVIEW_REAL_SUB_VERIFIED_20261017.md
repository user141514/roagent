# RoAgent 功能说明｜真实双子智能体验收

本说明源于 RoAgent Chat 的真实 DeepSeek 主智能体及两个子智能体的只读源码调研。内容仅为测试产生的模型报告，不是发行说明或架构权威。

**模型：** deepseek-v4-flash；**来源对话：** `conv_32991ebd035f44a0a528a1595c362d75`。

## 模型调研报告

## RoAgent 协作模式简介

本次任务只调用一次 `delegate`，派出两个独立子智能体；二者都真实执行了 `read_workspace_file`，并各自留下文件工具证据（`ev_8135...`、`ev_3845...`）。

**Sub 实现（只读执行）**：`native_chat_team.py` 按“无递归扇出”设计，单次最多 2 个子任务、线程池最多 2 个工作线程；当 `grandparent` 非空或 `allow_delegation` 为假时返回 `delegation_not_allowed`，故子级无法再次委派。

**Work 交接（显式终端）**：`work_handoffs.py` 把交接单定为本地“操作员提案”，与 Runtime Task 权限分离。`create()` 以 `prepared` 落库（任务 1–4000 字、request_id 8–128 字，同 worktree+request_id 幂等且不可改）；`attach()` 仅允许 `prepared → attached`，要求工作树一致、terminal_id 以 `term_` 开头，重启时未持有的 attached 单退回 `prepared`；`review()` 仅允许指定终端的 `attached → reviewed`，需 15–1000 字说明与 64 位十六进制 `output_sha256`，已 reviewed 不可覆盖。该模块只做 SQLite 持久化，不创建、不启动任何智能体或 PTY，也不生成 Runtime ActionTask。

**结论**：Chat 与 Sub 为只读执行；Work 涉及写文件，必须经过显式终端交接，`reviewed` 只是人工核验记录，不代表自动化任务成功。

## 验收范围与限制

- 子智能体仅使用只读工作区工具；本文件由 RoAgent Work 终端在确认交接后写入，不是 Chat 子智能体直接写文件。
- 工具及子代理结果需要按源码与持久回执再次复核。
- 本次确认的子智能体数：2；证据指纹数量：2。
