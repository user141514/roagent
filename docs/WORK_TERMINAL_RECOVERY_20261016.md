# RoAgent Work 新建终端：修复事实与验收（PC2，2026-10-16）

## 用户目标

恢复 RoAgent Electron 的 Work 页面新建终端能力。要求创建真实 PTY、进入目标工作树、接受输入、执行命令、保存 Chat→Work 交接状态，并可明确关闭。保留原有脏 Git 工作树及其他进程。

仓库：E:\roagent；分支：feat/mission-control-bilingual-v2；基线 HEAD：5975a5d。

## 找到的真实故障

1. 现场旧后台的 /integrations/local-git 超过 28 秒未完成，虽然 /health 与终端授权正常。来源发现阻塞了 Work 的可选目标。
2. PowerShell 继承了 Codex runtime cache 中的 PowerShell 模块路径，启动时出现 PSReadLine.format.ps1xml 发布者信任交互提示。这使得“PTY 已创建”不等于“终端可输入”。
3. Work 的启动目录以前仅相信 WinPTY cwd。另一次验收同时存在测试目标与实际选中项目不一致的问题：测试假设 E:\roagent，实际选中的是另一个 Orca 项目。
4. Orca 清单异步晚到时，UI 原来把 Git 项目列表整个替换掉。即便刚选中 E:\roagent，随后也可能被动切换目标工作树。
5. 原终端错误浮层可能显示在不明显的位置，用户无法判断创建失败的原因。

## 修复内容与不变量

- src/roagent/local_git.py：只对程序本身安装的源码根目录使用只读 .git/HEAD、.git/config 证据快速恢复主工作树，约 0.5ms；其他目录仍需要正常核验，不推断同盘其他工作树。
- frontend/src/components/studio-shell.tsx：Git 和 Orca 独立异步提交，任何一个可用源都能解除 loading；有限等待，避免永久阻塞。
- frontend/src/studio-projection.ts：Orca 项目与不重复的、经确认的 Git 项目同时展示；同路径只用于导航去重，不推断 Runtime ownership。选中项的 ID/路径一起保留。
- src/roagent/local_terminal.py：对 RoAgent 自己创建的 PTY 子进程，移除继承 PSModulePath 中 Codex runtime cache 的特定模块目录，保留其余模块位置、Codex 代理和父进程环境；不修改系统执行策略，不点击“始终信任”。
- PowerShell 启动前用 Set-Location -LiteralPath 设置经过核验的工作树，避免错误的默认启动目录。
- frontend/src/components/terminal-workspace.tsx 与 frontend/src/terminal-workspace.css：在 Work 工具栏附近展示 HTTP 错误，并允许显式重试。错误消失不代表模型推理已通过，只代表终端创建确认。
- scripts/qa_electron_chat_work.cjs：绑定准确的选中工作树；先注入一次 409 并验证错误显示，再创建真实 WinPTY 执行命令，核验交接和停止。
- scripts/restart_roagent_work_safely.ps1：默认仅 dry run；-Apply 时严格校验唯一 RoAgent 主进程、没有已登记终端/聊天会话/活跃 Task 后执行正常窗口退出和重启。禁止强制杀进程。

## 验收记录

1. Python 全量：355 passed；前端：58 passed；生产构建、Ruff 与 Git diff --check 均通过。
2. 隔离 Electron Work：新建终端、输出 PowerShell 提示符、输入、409 错误重试、关闭和 Task 事件不变，全部通过。
3. 完整 Chat→Work：四个工作区内真实终端检查（Python / 前端构建 / Ruff / git diff），人工 Review 记录，刷新仍可恢复同一 PTY，最后释放 PTY，全部通过。
4. 原实际 RoAgent 无用户终端、无 Chat 会话、无正在运行的 Task；正常关闭后重启。新后端监听 127.0.0.1:55864，并返回 source_root_verified_without_git_cli，证明加载了修复版。
5. 在上述真实新后端上再次创建 Windows PowerShell，实际执行工作目录判断，输出 WORK_LIVE_CONFIRMED_729；通过 DELETE 释放本次 PTY，最终 /studio/terminals 返回空数组。没有杀掉其他 Codex、Claude 或 Orca 进程。

## 验收边界

- 这里的成功是本机 PowerShell Work 终端与 Chat→Work，不等于重新验证 Claude/Codex CLI 的远程认证或收费推理。
- WinPTY 的原始输出包含 ANSI 光标重绘，不能要求输出标记始终处于原始字符串的独立行；测试必须检查执行事件、带新行的明确输出标记或真实渲染行。此前两次本机测试的解析器误报不代表终端执行失败。
- 当前工作树仍 dirty，无 reset/rebase/merge/push。本轮没有修改系统执行策略或全局 PowerShell 模块目录。
