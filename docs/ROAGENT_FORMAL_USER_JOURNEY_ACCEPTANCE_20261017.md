# RoAgent 正式用户流程验收 | 2026-10-17

## 目标与权威边界

在用户实际运行的 RoAgent 桌面中，证明：
`Chat → 真实 DeepSeek 主模型 → 两个真实 Sub → 结构化文件工具回执 → 明确交接 Work → 二次明确确认启动本机 PowerShell → 实际输出 → reviewed 持久回执 → 关闭测试终端 → 后端重启后恢复`。

此处的“人工确认”是**在用户授权下由测试控制器点击真实 Electron UI**，不是用户亲自逐项点击；`reviewed` 为 WorkHandoffs 的本地核验记录，**绝非 Runtime Core Task 完成事件**。模型输出从未自动执行为命令。

项目：`E:/roagent`，分支 `feat/mission-control-bilingual-v2`，原基线 HEAD `5975a5d`。本轮始终保护既有 dirty/untracked 文件、历史失败/成功证据、DPAPI Key、原 Work/Task 历史；没有 reset/rebase/stash、强制杀进程、批量提交或推送。

## 真实迁移与首个用户障碍

- 读取正式进程确认旧 Electron 主程序已正常退出，仅独立 Orca 回收服务仍运行。按桌面入口正常冷启动，新的 Python 运行时实测 `api_chat_protocol_version=2`、`work_handoff_protocol_version=1`，原 7 条 Chat 历史未丢失，API Key 和 DeepSeek Anthropic Messages 路由保持配置。
- 为真实 UI 验收，先保证无活动终端或 Runtime Task，正常退出本轮刚启动的桌面，再以绑定本地 127.0.0.1 的临时 CDP 调试端口启动相同真实持久数据库。与隔离 QA / 本地模型模拟器严格区分。
- **正式首次发送前发现真实 UX 故障**：DeepSeek 连接检查通过，`model_listed=true`，保存型号 `deepseek-v4-flash` 被服务端识别为兼容别名，但目录仅返回 `deepseek-flash` / `deepseek-v4-pro`，前端依据纯字符串包含判断错误禁用发送按钮。原首轮在发送前停止，未产生付费推理或新对话。
- 前端新增 `catalogModelUnavailable`，只为**同一当前已保存型号**放行经当前连接检查明确认证的别名；未知型号仍 fail closed，设置和目录改变时旧探测结果不会继承到新范围。新增先失败的模型选择回归测试，再修复、构建；没有暗改用户存储型号和 Key。

## 正式 Chat / Sub 结果

从实际 Electron UI 的发送按钮只提交一次用户请求；一次用户提交在真实模型工具循环中可产生多次上游模型请求，不能混为一谈。没有自动补发失败请求或重复已经完成的双 Sub 任务。

- 实际来源：`conv_9c37510631944fb59fe6118f3bc25ebf` / `turn_8bc01ff20bfa493496ec02684d5c3327`，执行型号 `deepseek-v4-flash`，`completed`，`error_code=null`。
- Chat 引擎真实调用 `delegate`，两个独立子智能体各自完成一次 `read_workspace_file`，分别读取 `frontend/src/work-handoff-plan.ts` 和 `frontend/src/components/chat-work-handoff-dialog.tsx`。
- 持久事件：子智能体 started=2、completed=2、failed=0；已完成只读文件工具=2。主模型完成汇总；Runtime Core events 未改变；创建 Work 终端数仍为 0；渲染异常 0。
- 回执：`D:/Tools/roagent-ui-preview/roagent-live-acceptance-20261017/after-alias-fix/P02-real-sub-receipt.json`；正式真实模型截图 `P02-live-deepseek-sub-result.png`。

## 正式 Work 两次确认与终端验收

- 在同一真实来源回合的 Chat 交接弹窗先点取消，Work 列表仍为 0，终端 0；再次显式确认后，新建唯一 `prepared` 提案：
  `handoff_535c5de29980426ca35808244a6ff189`，精确绑定上述 conversation/turn、`E:/roagent` 与两 Sub 的持久回执。仍未创建终端或 Runtime Core Task。
- Work 中先打开“确认启动 Work 终端”弹窗，取消后仍为 0 终端；再次显式确认才创建唯一运行的真实 PowerShell：
  `term_762dee9df65849f291a2f74bde152868`，交接单状态 `attached`。
- 等到真实 PowerShell 提示符后，仅发送固定的自有验证命令 `Write-Output 'ROAGENT_PRODUCTION_WORK_20261017_PASS'`，用输出标记判定程序确实执行，而非把终端回显、模型字符串或单个 HTTP ACK 当执行成功；未执行 Chat 模型正文，未写用户文件。
- 经真实 UI 输入 Work 审查说明，后端以终端输出计算 SHA256 后记为 `reviewed`：
  `eaa5a443808ec78be237727d13e9d7dc8980e553cd98980de007e8749b16a803`。
- 实际 Electron 前端刷新后，`reviewed` 仍可见，终端仍只有原来的一个，不重发命令。随后通过本轮拥有的确切 terminal ID 正常关闭；再次独立读取后终端数=0、活动 Runtime Task=0、交接仍 `reviewed`，前述 SHA 保持不变，Runtime Core 事件未变。
- 成功回执：`.../real-handoff/P04-handoff-receipt.json`、`.../real-terminal/P10-live-work-reviewed-receipt.json`；正式 UI 截图在对应目录 P03/P04/P05/P06/P07/P09。P08 截图曾因 Chromium 截屏接口超时而不可用；同一过程的 UI 状态和重载后 P09 截图已独立通过，未把截图超时伪装成功。

## 关闭终端后的对抗式重放

- 先通过 Windows PowerShell 5 `Invoke-RestMethod` 读取已存的中文 `review_note` 再重放时，因该客户端对无 charset 的 JSON 响应使用旧编码解释，观察到文字长度由实际 84 字符膨胀为 184 字符，重放返回 409。这不是等价请求，不能记为后端幂等失败。
- 改用 Node UTF-8 fetch/JSON 独立读取**完全相同的原 note**：终端关闭后，相同 terminal ID / note 重放返回 HTTP 200，整个持久记录字节语义保持一致；故意更改 note 返回 HTTP 409，后端状态、SHA 和 Runtime events 均不变，无终端被重新启动。
- 审计程序：`scripts/qa_live_roagent_review_replay.cjs`；回执 `D:/Tools/roagent-ui-preview/roagent-live-acceptance-20261017/replay/P11-review-replay-receipt.json`。

## 生产进程恢复与最终权威状态

验收结束后，先核对 8 条历史 Chat 无运行/取消中回合、无活动 Runtime Task、无 PTY、仅一份 `reviewed` 回执。然后只对本轮拥有的调试版 Electron 主窗口请求 `CloseMainWindow`，确认正常退出，没有强杀或结束 Orca 回收服务。临时 `38745` CDP 端口确认关闭。

再以正常 Electron 入口冷启动。最后读回的进程/后端身份（**本次观测，不是永久端口或 PID**）：

- Electron PID `26956`，直属 Python 后端 PID `82844`；正式 API 端口 `62273`，前端 UI 端口 `62283`。
- Chat v2、Work v1；上述来源 Chat 仍 completed，两个 Sub 完成证据仍存在；唯一交接仍 reviewed，SHA 未变；终端 0；临时调试端口监听数 0。
- 真实运行中的 UI HTTP 200，引用 `/assets/index-CCYM_dd9.js`，与当前 `frontend/dist/index.html` 一致，HTML 全文相等。

### 回归与仍未证明的范围

- Python 全量 `482 passed`，一个既有 Starlette/httpx 测试客户端弃用警告。
- 前端全量 `103 passed`；TypeScript/Vite 生产 build PASS；QA Node 语法、Ruff、`git diff --check` PASS。所有测试端创建的临时终端均已按自身所有权关闭。
- 真实交接检验是“授权人通过 UI 两次确认创建空白终端，再运行固定可核实命令”，**没有**验证任意模型代码写入、跨进程崩溃后继续正在运行的 PTY、分布式调度或自动执行完整 Work 计划。源模型报告不是 Runtime 任务权威。
- 本轮主要是主代理对抗式审查和真实产品级流程测试；不冒充已经完成独立 Orca reviewer 或用户亲手逐次点击。
- 原 worktree 和 Git 历史保持现状，不执行自动合并/提交/push。恢复以当前 Git、运行中端口、持久数据库与此回执交叉验证，不能把这里的 PID/端口视为固定身份。
