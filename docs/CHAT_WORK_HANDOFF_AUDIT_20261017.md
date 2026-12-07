# RoAgent 原生 Chat → Work 回合交接：实施与证据审计（2026-10-17）

## 目标、工作区与既有状态

用户明确要求在 `E:/roagent`、分支
`feat/mission-control-bilingual-v2` 接续真实测试断点：Chat 与两个
Sub 的读证据不得与 Work 写操作混为一谈。严禁 reset/rebase/stash、
自动重跑已通过的 DeepSeek 请求、自动调用 shell、覆盖已有文件和将
UI/模拟器结果冒充模型调用。原有大规模 dirty worktree 均保留。

### 对上一轮产物的事实审计

- `docs/ROAGENT_FEATURE_OVERVIEW_REAL_SUB_20261017.md` 是第一轮部分失败证据。
  两个真实子智能体都报 `budget_exceeded`，随后由主智能体直接补读源码。
  该测试**不是**两个成功 Sub 协作，已保留原文件、不删除或重写。
- `docs/ROAGENT_FEATURE_OVERVIEW_REAL_SUB_VERIFIED_20261017.md` 是第二轮
  缩小范围后成功的模型生成文档，观察到两个 Sub 各自的
  `agent.completed` 和真实 `read_workspace_file` 证据、
  主智能体最后汇总、测试控制器完成 Work 终端写入/验收。
  文件 2042 bytes，实际 SHA-256
  `b1d21978a9645c3e2b551891269a004edcc505d4bccadba2d993382d8087a04c`。
  本轮逐段对照 `native_chat_team.py` 和 `work_handoffs.py`，
  其关键约束（并发≤2、不能递归委派、交接由操作者显式启动、
  `prepared → attached → reviewed`、不创建 Runtime Task）与源码一致。
  原始模型报告中 `ev_8135...` 等只是缩写的引用；
  上轮使用临时 SQLite，测试退出后已删除，**不能从本轮重新获取完整
  源事件数据或据此独立复算每个证据哈希**。保留这个审计限制，
  不编辑已由 Work 校验过哈希的文件。
- Chat 的只读存储扫描上一轮已真实完成：
  `list_drives`、`inspect_directory` 均有模型事件和真实 OS 返回，
  没有更改 Runtime Core 事件。
- 第二轮测试的 `reviewed` 由**测试控制器**通过已存在的 Work API 产生，
  是具备终端输出 SHA256 的观察性验收回执，不是自然人亲自点击 UI
  或 Runtime Task 的完成证明。因此本轮首次补齐正式用户界面这段路径。

## 合成而不是复制 Orca 的模型

Chat/Work 不建立另一套任务执行/文件写入权威：
- ChatRuntime 持有永久 Chat turn、SSE事件、Sub与工具证据；
- WorkHandoffs 持有本地操作者交接方案、来源对话和新来源回合标识、
  `prepared/attached/reviewed` 记录，仍然不是 Runtime Core Task；
- LocalTerminalManager 持有当前 Python 进程创建的 ConPTY。
  建终端和执行命令是不同的操作，用户确认创建空白终端不等于
  同意运行模型正文。
- Runtime Core 的 Task/资源与命令接受机制完全未被新增路径篡改。

### 后端身份与效果护栏

- WorkHandoffs 原 SQLite 表无损新增可空 `source_turn_id`，历史数据兼容。
  建交接单时需验证该 Chat 回合在相同真实工作树内、且并非正在运行。
  同 worktree + request_id 唯一；重放改绑 conversation/turn/text 拒绝。
- API 的 `LocalTerminalCreate` 增加可选合法 `request_id`。
  `LocalTerminalManager` 在一个进程所有权周期内以该 ID 去重；
  参数不一致返回 409，同 ID 且终端已关闭返回 409，
  不偷偷重新启动。**旧的手工终端入口不受影响**。
- Work UI 在发创建请求前先显示原始来源、目标工作区、
  子任务成功/部分失败、工具数及证据摘要，来源不可验证则禁止启动；
  用户必须再次确认才会创建一个空白 PowerShell。
- 同一交接使用稳定创建 ID，网络返回未知后刷新服务端 Work/PTY 清单；
  不自动发送命令、不自动重发模型、不自动改 Runtime Task 状态。
- 新 `work_handoff_protocol_version=1` 是正式 Python 后端的能力标记，
  前端/Work 会检查；运行中的老后端未热加载时禁止调用新版交接
  和幂等终端路径，**不影响旧 Chat 文本模型功能**。

### Chat/Work 正式 UI

- 每个已结束（非取消）的 Chat 回合可查看 `交给 Work`；
  未发送草稿存在时锁定入口并提示先保存草稿。
- 第一次原生 dialog 明确显示来源 conversation/turn、工作区、
  子智能体完成/失败个数与证据项目，用户确认后只创建交接单并进入 Work。
- Work 再读取原始 Chat 回合的持久事件进行投影，不复制一套权威；
  内容过长的任务说明收进折叠区，默认展示明确 Sub 回执与工作区。
- 第二次原生 dialog 明确说明将启动空白 PowerShell，不自动执行
  Chat 输出，只有再次确认才允许创建并关联终端。
- `reviewed` 仍要求操作员另填真实验收说明，原有后台复核逻辑未削弱。

## RED→GREEN 收据

1. 后端新增测试先失败：同 request_id 的终端创建产生两个不同 term_id；
   不合法 request_id 竟被接受。修复后重复请求只得到同一 term_id，
   更改启动参数/已关闭终端重放返回409。
2. Work API 新测试先失败：原交接表无 `source_turn_id`，
   错误来源无法绑定。迁移后验证来源对话及指定回合，
   拒绝不存在的回合与正在运行的回合；旧交接兼容。
3. 前端新增 `work-handoff-plan.test.mjs` 6 项：
   冻结请求文本和稳定 ID、工作区差异拒绝、取消和正在运行不可交接、
   UNKNOWN/部分结果明确标记、源证据与终端请求身份不混淆。
4. 独立真实 Electron + FastAPI + 真正 PowerShell (ConPTY) 的
   `ROAGENT_QA_CHAT_WORK_UI=1 node scripts/qa_native_chat_desktop.cjs`
   输出 `CHAT_WORK_REAL_ELECTRON_EXPLICIT_HANDOFF=PASS`：
   测试环境以**合成已完成 Chat/Sub 来源**写入独立临时 SQLite，
   没有任何真实模型请求，且先前真实 DeepSeek 任务未重跑。
   操作者测试驱动在 GUI 中先取消第一次确认，验证0交接/0终端；
   再确认创建唯一交接，Work 可见同源回合与两个 Sub 的回执；
   Work 终端确认弹窗先取消（0终端）后再次明确确认，
   创建并关联1个真实 PowerShell；
   相同 request_id 重放不多开，参数变动返回409；
   前端断网与刷新后仍只1终端，Runtime Core 未变，清理只触及
   本次测试自身的终端进程。
5. 五张截屏：
   `H00-chat-work-proposal-operator-preview.png`、
   `H01-work-source-sub-evidence-no-terminal.png`、
   `H02-work-terminal-second-explicit-confirmation.png`、
   `H03-work-terminal-attached-evidence.png`、
   `H04-work-recovered-after-network-refresh.png`，
   均在
   `D:/Tools/roagent-ui-preview/roagent-electron-chat-work-evidence/`。
   经实际截图审查，初版 Work 证据被136px折叠截断；
   已将任务大段模型输出收进可展开说明、单独优先展示来源回执，
   第二次截图验证结构更清晰。
6. 最终全套回归：Python `482 passed`、一个既有依赖弃用警告；
   前端 `102 passed`；TypeScript/Vite 生产构建 PASS。
   OpenAPI 与生成客户端类型已重新同步，`test_runtime_client_codegen` 通过；
   版本栅栏加入后重复执行的隔离 Electron 验收仍 PASS，测试自有
   Electron/Python/PTY 正常退出；所改文件 Ruff、Node 检查和
   `git diff --check` 通过。

## 已知限制与恢复决策

- 本次界面确认是**测试控制器点击真实 Electron 界面**，它不是
  实际用户的鼠标验收；真实模型上一轮的 Work 写入通过 API 控制器，
  当前轮没有重复付费推理。
- **Chat 模型仍不直接自动运行 Work 终端**。这是权限设计；
  Work 启动以后终端操作须用户自行决定，Sub 不具备 shell/写文件能力。
- 终端 request_id 的去重只在活着的 LocalTerminalManager 进程周期内有效，
  后端重启时旧 PTY 失去归属，持久交接重新回落 prepared 并保留前次
  terminal ID，界面使用不同的恢复请求 ID 请求新的人工确认。
  不宣称可以跨 Python 崩溃无损复活原终端。
- **正式桌面尚未部署新版 Python：**最新只读检查发现 RoAgent
  主进程 PID 70708、旧 Python PID 12588、API 端口 58212；
  `api_chat_protocol_version=1`，`work_handoff_protocol_version` 未返回，
  且当前 Work Terminal 清单有 **1 个已登记终端**。
  历史对话数1；其中一次历史回合读取返回错误，无法全面断言无
  活动 Chat 回合。安全重启脚本明确拒绝，不能绕过。旧前端可能读取
  新的 CSS/JS，但新增能力标记不存在时会禁用新 Chat→Work 操作。
  用户如有未发送草稿须先复制/保存；然后正常结束工作终端及桌面，
  再显式确认安全重启。不得强制结束进程、清理脏工作树或丢失会话。
- 看门狗精确目标
  `[private conversation link omitted]`
  Registry 已唯一登记、观测可读、connected=true、failure count=0，
  最近期状态 `blocked`，其观察/等待机制不是本项目修改的 Runtime Task；
  不重复注册、不开第二实例、不自行注入新提示词。

**首个待跨越的下一状态：**对用户正在使用的正式 RoAgent，确认并安全
完成 Python 进程版本更新、加载 `work_handoff_protocol_version=1`，
再由用户实际在正式 Chat 界面自行确认一次交接及 Work 终端，
将该真实用户操作的来源绑定和输出回执与隔离验收对齐。
如仍有进行中会话/未发送草稿，则不得强行重启；明确记录并等待人工操作。

## 同日后续：Chat → Work 对抗式接口回归（未部署）

本轮先只读重查 `E:/roagent` 的 Git 状态；仍为 `feat/mission-control-bilingual-v2`、`5975a5d`，保留全部既有 dirty/untracked 文件，没有 reset、rebase、stash、删除或模型重发。正式 Electron PID 70708、旧 Python PID 12588 仍运行；本轮独立查到本地 58212 端口的运行后端返回 `api_chat_protocol_version=1`、无 `work_handoff_protocol_version`，终端登记数为 0。**0 个终端不等于 0 个未发送草稿**，没有强制重启或声称新代码已部署；PID/端口只用于此时观测。

对抗式审查聚焦 API 而非重复隔离 GUI 测试，发现并做 RED→GREEN：

1. **非法来源状态**：前端 `buildChatWorkIntent` 拒绝 `cancelled`，但 `POST /studio/work/handoffs` 旧后端只拒绝 `queued/running/cancelling`，直接携带真实已取消的来源回合时仍返回 200 并创建 `prepared`。新增 API 反例测试先真实失败；后端改成仅允许 `completed/failed/unknown`，未定义状态 fail closed。补正向测试确保 `failed/unknown` 可以继续以待核实提案交接，**不等于执行成功**。
2. **成功回执失联**：后端 `reviewed` 已写入 SQLite，但 `POST /studio/work/handoffs/{id}/review` 的相同请求重放会先访问旧 PTY；若首个成功响应丢失、随后终端消失，重放返回 409，违背已有持久审查结果。新增“提交成功→PTY 消失→完全相同请求”反例先真实失败；修复后复用 `WorkHandoffs.review()` 的不可改写幂等判断和数据库原 SHA256，返回已存回执，无需重读已不存在的终端。错误 note / terminal ID 仍拒绝；**首次提交仍必须有真实终端输出证据**。

最终针对改动的 `tests/test_work_handoff.py` 7 passed；`tests/test_work_handoff.py + tests/test_local_terminal.py` 18 passed；随后 Python 全套 482 passed、前端 102 passed、TypeScript/Vite build PASS，Ruff 和 `git diff --check` 通过。全套 Python 完成后只增强了同一测试中的 `failed/unknown` 正向断言，针对该测试又重跑 7 passed。唯一依赖警告仍是测试客户端的 Starlette/httpx 弃用提醒。无真实模型调用、无正式 GUI 操作，也无 Runtime Core 事件写入。

**尚待验收**：当前运行桌面仍是旧后端，无法证明真实用户确认路径已经上线；须在用户先保存草稿并正常退出该应用后安全重启，重新读取 API 版本和进程归属，再由用户在正式 Chat 中自行完成两次显式确认，核对 Work 与终端回执。本轮是主代理自我对抗审查，不冒充仓库要求的独立 Orca reviewer 审计。

## 追加：按用户流程的 UX 改进与真实 Electron 验收（2026-10-17）

目标：用户从 Chat 查看 Sub 证据、确认交接目标、确认关联终端、在窄屏和中断后继续操作时，必须知道每一步真正产生的效果；模型输出不自动变成终端命令或 Runtime Task。

### 截图驱动的 RED → GREEN

1. 真实隔离 Electron 基线流程先通过，但 H00 截图显示确认窗突出长内部 ID 而非用户原始任务。新增限长 `source_goal` 纯前端投影并优先展示，完整对话 ID 与任务说明仍可展开核对；后端任务正文、稳定请求身份及权限不变。
2. 新增 390×430 小屏几何门槛，第一次真实失败：固定确认区底部为 458.9px，超出 430px 可视高度。原因是通用 `.studio-native-dialog` 的 85dvh 高度约束覆盖了新弹窗内部布局。修复为固定标题 + 单独滚动区域 + 固定底部动作栏；真实复测按钮始终可见。补充 Esc 取消，不得产生任何交接。
3. Work 的 `prepared` 状态中，原有未绑定交接的“打开 PowerShell”空状态按钮与“确认启动 Work 终端”并列，易导致用户建错终端。现在前者在待交接状态隐藏，工具栏手动创建项明确写“独立终端”，保留通用手动能力。
4. Work 卡片首次只显示长来源 ID 和 Sub 统计。新增原始来源回合的目标摘要，从已验证的持久 Chat 历史读取，并将完整来源对话与回合 ID 收进可展开区域；不复制模型执行权威。390×650 实测按钮、目标和终端区可见，无水平溢出。

### 独立用户路径验收

- `CHAT_WORK_REAL_ELECTRON_EXPLICIT_HANDOFF=PASS`：真实 Electron、FastAPI、真实 PowerShell PTY；取消或 Esc 不创建交接，确认交接仅 prepared，第二次明确确认才创建唯一 attached 终端；重复请求去重，网络断开/刷新后仍唯一，测试只清理自身 PTY，Runtime Core 事件未变。
- `API_CHAT_REAL_HTTP_TOOL_SUB_E2E=PASS`：API 设置、路由识别、连接检查、只读真实 OS 工具、Markdown、模型切换、两个独立 Sub 执行回执、网络补读、取消、390px 手机 UI。模型决策由明确标记的本地 HTTP simulator 产生，没有任何真实付费模型调用。
- 完整检查：Python 482 passed（1 条既有测试客户端弃用警告）；前端 102 passed；TypeScript/Vite、Node 语法、Ruff、Git diff whitespace 均 PASS。

证据写入全新的 `D:/Tools/roagent-ui-preview/roagent-user-journey-20261017/`，包括 `baseline/`、`final-work/`、`chat-sub/`，以及保留的 `red/`、`layout-debug/` 和 `work-goal-red/` 失败证据。QA 脚本新增 `ROAGENT_QA_EVIDENCE_DIR` 可指定隔离输出目录，不覆盖之前的历史截图。

**部署边界**：正式用户桌面仍返回 `api_chat_protocol_version=1`，不返回 `work_handoff_protocol_version`；最新只读检查端口 58212 的终端枚举数为 0，不能据此证明未发送草稿已保存。没有强制重启、没有运行真实用户的两次点击、没有重复执行之前的 DeepSeek 实际模型请求。等待用户正常保存草稿并退出桌面后，再安全启动新后端，按实际版本与原始用户点击验收。

最终 UX 对抗式复查另收紧了跨交接单的来源缓存条件：当浏览器暂留旧来源历史时，当前来源对话 ID 或工作树不匹配就视为 **unverified**，不能因为旧历史对象存在而允许创建关联终端；独立终端入口的 `aria-label` 也明确标注“独立”。上述逻辑经过 TypeScript 构建、102 项前端回归和再次独立 Electron Chat→Work 路径验收；未专门注入跨交接单并发故障，不能把静态防护误报为该竞态的实际端到端复现。最后一轮截图另存 `final-a11y/`。

## 最新权威转移：已完成正式桌面端到端验收（2026-10-17）

**本文件前文的“正式桌面旧后端/未部署/需等待用户退出”是历史时点结论，现已被最新真实运行证据取代。** 完整恢复与验收凭据以 `docs/ROAGENT_FORMAL_USER_JOURNEY_ACCEPTANCE_20261017.md` 为准：正式 Electron 已加载 Chat v2 + Work v1；一次真实 DeepSeek Chat 用户发送产生两个独立成功 Sub 和两份文件工具回执；精确来源已通过两次显式 UI 确认交接、真实 PowerShell 输出与 reviewed+SHA256；终端关闭后同一 review 重放 200、篡改 409；正常重启 Python 后仍保留 Chat/Sub 与 reviewed，终端为 0，临时本机调试端口已关闭。最新回归 Python 482、前端 103、构建通过。此流程由用户授权的测试控制器操作实际桌面，不宣称真人亲手点击，也不宣称 Runtime ActionTask 已完成。


