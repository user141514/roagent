# RoAgent Native Chat 执行闭环 — 设计与实施计划

> 当前产品入口已收敛为 API-only Chat + Sub。请先读 `docs/API_CHAT_V1_20261017.md`；本文保留原生循环的实现历史，不再恢复 OMP/Codex/RoAgent 多引擎选择界面。

日期：2026-10-17。用户已明确要求按上一轮确认的设计直接实施；本会话内顺序执行，不再重新讨论产品方向。

## 目标与边界

Chat 自身拥有模型→受控工具→结果回传→继续推理的循环，后续委派复用同一循环。Orca/orca-sub 只作为设计参考，不是运行依赖。不通过外部 CLI 的 prompt/result 映射冒充任务执行。

第一版交付：真实只读磁盘容量/目录构成检查、工作区目录和文本检查、最多两个子智能体委派、SSE 增量输出与断线补读、真实调用卡片、Markdown、安全取消。现有 Codex/API/OMP 历史保留。不引入任意 shell、文件修改、权限提升或写入型工具。目录扫描的逻辑文件大小不是卷的实际分配占用；超时/拒绝访问必须显示部分证据。

## 唯一所有者

- ChatRuntime 的 SQLite 是会话、回合和工具/子智能体执行回执的唯一写入者。原 Runtime Core 继续独占 RoAgent ActionTask、写工作树及 ResourceClaim 的权限。
- 原生循环只消费模型的结构化 toolCall；自然语言中的“已调用”不能创建任何执行记录。
- 模型传输使用本机安装的 pi-ai SDK 和官方 AuthStorage/ModelRegistry 接口，不启动 omp/codex/orca CLI，不创建 OMP AgentSession，不把工具循环交给其 TUI/RPC。
- Python 执行器管理工具验证、执行预算、取消、子智能体和持久回执。SDK 仅承担模型请求及 provider 自有授权，凭据不跨进程输出、不进入 Chat 数据库或浏览器。
- 数据采集可写入 RoAgent 私有证据数据库；不可改动被扫描文件。工作区文本只读与全盘元数据权限分别声明，子智能体只能继承或缩小权限。

## 不变量与反例

同一 send request_id 不重复启动；同一 agent_id+tool_call_id 不能以不同参数重用；流丢失不触发重新提交；前端取消订阅不取消任务；用户停止传播到已拥有的模型/子任务；进程关闭未确认的结果保留 UNKNOWN。前后端 capability 不符禁止提交。模型停输出不是任务证据。

反例：主模型说已派两个子智能体，而实际只有字符串。验收必须查到两个不同 agent_id、父子关系、各自模型调用及工具证据。另一个反例：页面刷新把上一批 delta 追加两次；用数据库快照 cursor + 单调 SSE 序号去重。

## 实施顺序

1. [x] 安全本机工具：list_drives、inspect_directory、read_workspace_file；卷身份、越权/链接/已知凭据目录拒绝、取消和扫描预算已实现并通过测试。
2. [x] 原生 SDK 传输代码与只读模型目录：固定模型、medium、typed delta/terminal；不启动 AgentSession/RPC CLI。真实推理见第8项，不以目录发现冒充推理成功。
3. [x] 执行循环：结构化 toolCall→持久回执→真实工具→toolResult→后续模型轮次；通过脚本模型驱动的真实文件系统工具验收。
4. [x] 同循环委派：depth=1、最多2子智能体、并发<=2、相同授权工作区、独立上下文、父子取消及部分失败回传；通过单元和隔离桌面验收。
5. [x] 原生 SSE：原子快照/cursor、owner-key fetch流、heartbeat、游标补读、去重、页面刷新/网络重连不重发；通过真实 Electron 故障注入。
6. [x] 前端：RoAgent 执行入口、显式只读范围、后端活动卡片、成熟 CommonMark/GFM、窄窗口和正常滚动；没有增加新控制台。
7. [x] 本轮全套回归、生产构建、隔离 Electron 工具/委派/刷新/取消验收，以及正式实例安全启动和前后端版本核验。具体证据见文末。
8. [ ] 真实大模型自主工具与委派验收：本轮探针被平台安全检查阻断，未通过；不得换通道重复该被阻止动作。不能用fixture代替此门槛。
9. [ ] 独立审阅：已自审并补反例测试，但本轮未完成独立模型/人工代码审计，不宣称已完成。

## 固定预算（可在后续事实支持下调整）

一次 Chat run 的主/子模型请求共享上限 16；每次输出最多4096 tokens；思考强度medium；整轮600秒、单次模型请求180秒且支持取消；最多16次工具执行；最多2个子智能体且禁止再次委派。扫描最多100000目录项和30秒，跳过重解析点/符号链接，不递归到另一个卷；未覆盖部分明确报告。读取工作区文本<=32KiB且排除凭据、.git、.env等。

## 验收契约

真实任务A：从 RoAgent Chat 输入“查看本机各盘符容量/已用/剩余，只读，展示工具调用并输出表格”。必须有真实模型toolCall、系统返回值、后续模型回复、完成回执和DOM表格；不是外部PC2命令喂给聊天。

真实任务B：从相同入口显式要求两个子智能体分别分析D/E盘目录构成；要有真实子agent_id、各自工具结果、父级汇总、扫描范围/缺失说明；不能把并行Python扫描称为两个LLM子智能体。

故障测试：无模型/凭据、拒绝工具、参数非法、越权路径、扫描权限不足、stream中断、重复消息、SDK失败、子任务部分失败、停止竞态、后端重启、版本不匹配、Markdown恶意链接/HTML、前端刷新。保留所有旧工作树和历史，不运行清理或合并。

## 恢复断点

工作区 E:/roagent，分支 feat/mission-control-bilingual-v2，基线 HEAD 5975a5d。已有大量未提交/未跟踪改动，不能 reset/rebase 或批量提交。

## 2026-10-17 本轮实现与验收收据

### 已落实的所有权与交互

- 原生模式 `native_agent` 通过 `NativeChatEngine` 拥有模型—工具循环。模型 SDK 只生成结构化响应；工具执行、共享预算、子智能体并行和取消均由 RoAgent 后端承担，不调用 Orca/OMP/Codex agent CLI。
- SQLite `ChatRuntime` 继续为唯一 Chat 写入者；`NativeReceipts` 在执行前提交工具身份，保存真实结果，重复/不同参数/未知结果分别处理。没有建立另一套竞争性的 Task 状态。
- `frontend/src/native-chat-stream.ts` 负责读取 SSE、UTF-8/CRLF 分帧、按seq去重、旧快照栅栏和GET-only重连。新模式不再每650ms重读整段历史；旧模式兼容保留。
- `NativeChatActivity` 只消费结构化持久事件。卡片列出真实工具、执行者、范围、时间及证据ID；子智能体明确父子关系，部分/失败/未知不伪装成功。观察台共用这些事件的可读标签，不复制工具内的私密正文。
- 已切换到 react-markdown + remark-gfm 的标准渲染，禁用原始HTML与远程图片，链接限制协议；Markdown代码按需加载，最终主包约444.61kB，构建不再触发此前500kB警告。
- 原生模式支持显式 `workspace` / `local_storage` 两种只读范围。子智能体继承当前范围、不能递归委派；已知凭据/应用状态目录与越权文本读取拒绝。无shell、写文件、删除或权限提升工具。
- 新建、没有历史偏好的 Chat 默认选原生模式；已有 Provider 偏好和历史不被迁移、覆盖或重发。原有 Work/Settings/Codex/API/OMP 入口保留。

### RED → GREEN 与自动化结果

新增并观察到失败再修复的反例包括：SSE重复追加、错会话、旧快照覆盖、流断线错误重发；从模型散文伪造子智能体；标准GFM/危险HTML；模型构造失败留下运行中假象；已知本地应用凭据文件泄漏；观察台把子输出delta当事件。

最终自动化：
- `uv run pytest -q`：413 passed，1条已有Starlette依赖弃用警告。
- `npm --prefix frontend test`：85 passed。
- TypeScript/Vite生产构建通过；OpenAPI快照已重新生成并通过一致性测试。
- 原生模块、ChatRuntime/API、相关测试和验收脚本的Ruff/Node语法/diff检查通过。
- 既有设置界面隔离Electron回归通过，明确选择旧Codex偏好以验证兼容，没有模型请求。

### 真正执行过的桌面测试与限制

`node scripts/qa_native_chat_desktop.cjs` 使用独立临时数据库与真实Electron、真实FastAPI、真实NativeChatEngine、真实OS工具；**仅模型决策替换为明示的脚本fixture，不访问模型凭据、不发送付费推理**。

已实际操作并确认：
1. 从Chat点击发送磁盘任务，后端list_drives读取实际卷字节数，模型fixture收到toolResult并逐段输出；DOM正确渲染四列表格。
2. 输出期间刷新，依靠cursor补读后与数据库最终回复完全相同，user事件只有1条。
3. 新请求委派两个独立子上下文，对D:/、E:/各做max_entries=50、seconds=1的真实有限元数据扫描；收到两个子agent_id与工具回执，父级汇总标注部分证据。
4. 前端网络离线2.2秒再恢复，后台不重新派发；取消第三个请求传播到执行器并保存cancelled。
5. 390px窗口无横向溢出，侧栏退出后不遮挡内容；工具/子任务卡片可见。测试进程及其Python子进程均按自身归属关闭。

验收遇到的UI问题已根据截图修正：过大的引擎区域压缩、Markdown盘符反斜线导致表格列错位（fixture的合法Markdown修正）、任务列表checkbox样式、增量输出强制全页面滚动。测试宿主在后台被Chromium节流导致点击/帧等待停滞，已仅在隔离宿主禁用backgroundThrottling；生产执行没有改用测试模型或隐藏补丁。

证据目录：`D:/Tools/roagent-ui-preview/roagent-electron-chat-work-evidence/`。
- `native-chat-isolated-acceptance.json` 明确 `kind=scripted_model_real_os_tools`、`paid_model_requests=0`。
- `V10-native-stream-in-progress.png`、`V11-native-real-os-markdown-after-reload.png`。
- `V12-native-child-tools-after-network-reconnect.png`、`V13-native-chat-mobile-cancelled.png`。

### 正式实例激活

在确认没有正式RoAgent主进程后正常启动新实例，未强制终止用户进程：
- Electron主进程73896，所属Python后端12632，API端口54869；Runtime ready，Git root为E:/roagent。
- 实际运行的 `/studio/chat/config` 返回 `native_chat_protocol_version=1`。
- 正式前端端口54878返回HTTP200，引用当前构建 `index-BfJtAAgV.js`，包含 `native_agent`。
- 只读 `/studio/chat/native/models` 返回 `available=true`、35个模型、`transport=native_model_sdk`，所选默认候选在列表中。这不等于一次成功推理。
- PIDs/ports只是本次观测，恢复时须重新发现，不能当永久身份。

### 首个仍未通过的验收门槛

`uv run python scripts/qa_native_chat_loop.py` 的真实模型调用本轮被平台安全检查阻止。没有通过其他通道重发这次被阻止动作。因此，当前正确结论是：**原生实现、真实OS工具、隔离交互与生产加载已验证；真实大模型自主选择工具、长任务以及委派推理尚未完成本轮验收。**

后续恢复先重读此断点，不重做已通过部分、不声称fixture是大模型。用户可在正式Chat自行选择RoAgent并显式授权本机存储元数据，执行约定的短磁盘任务；收到真实结构化调用、后续模型回答和最终回执后才补上模型验收。原生执行仍是本地只读版本，不宣称已支持跨主机、任意工作树写入或后端进程死亡后的自动续跑。
