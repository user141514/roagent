# RoAgent

RoAgent 是一个面向本地编码智能体的 **agent harness**。如果你已经在用 Codex CLI 或 Claude Code，RoAgent 提供一个桌面工作台，让你选定 Git 项目和工作树，在对应目录里启动智能体，并把前面讨论的任务、查过的文件和最后的验收结果留在一起。

## 从一个问题到一次验证

以 RoAgent 自己的仓库为例。假设你要调整交接界面，想先弄清楚「从 Chat 交给 Work 时，哪些信息需要保留？」

1. **在 Chat 里调查。** 选中仓库，把问题发给主智能体。可以打开本轮的 **Sub**，让它派两个只读子智能体分头找实现和测试。你能看到它们读了哪些文件，再看主智能体的汇总。
2. **把有用的结论交给 Work。** 从这轮对话创建交接单，确认要验证的问题和目标工作树。点击「创建交接终端」并确认后，会在该目录打开一个空白 PowerShell。以这个例子来说，可以在仓库根目录运行交接测试。

   ```powershell
   node --experimental-strip-types --test frontend/tests/work-handoff-plan.test.mjs
   ```

3. **留下结论。** 看过终端输出后，把通过了什么、还有什么没验证写进交接单。下次打开交接单，仍能查到它来自哪轮对话、当时用了哪些工具，以及你是怎样验收的。

如果任务本来就适合交给 Codex 或 Claude，可以直接从 **Work** 开始。选择工作树和已安装的 CLI，在交互终端里照常工作。

## 可以接入什么

| 入口 | 接入方式 |
| --- | --- |
| **Codex CLI、Claude Code** | RoAgent 从本机 `PATH` 识别 `codex` 和 `claude`，在 Work 中提供对应的终端启动选项。沿用各 CLI 自己的登录和配置。 |
| **模型 API** | 在设置中填写 API 地址、协议、模型和密钥，供 Chat 和 Sub 使用。支持 OpenAI Responses、Chat Completions 和 Anthropic Messages。Sub 默认关闭，开启后每轮最多委派两个只读子智能体。 |
| **Orca** | 已使用 Orca 的用户可以在工作台查看它登记的项目、工作树和工作进程。Orca 作为编排器单独接入。 |

桌面端由 Electron 和 React 构成，Python/FastAPI 提供本地服务，SQLite 保存任务与事件。需要追查某一步时，可以打开**观察台**，按时间线找到记录，再查看它的来源。

## 在 Windows 上运行

准备好 Git、[uv](https://docs.astral.sh/uv/) 和 Node.js 22.12 或更高版本（含 npm）。在 PowerShell 中运行以下命令。

```powershell
git clone https://github.com/user141514/roagent.git
cd roagent
uv sync --locked --python 3.13
cd frontend
npm ci
npm run desktop
```

`npm run desktop` 会构建前端、打开桌面窗口，并启动本地 Python 服务。首次体验可以直接选刚克隆的 RoAgent 仓库。用 **Work** 打开 PowerShell，或先在设置里配置模型，再用 **Chat** 提问。

## 延伸阅读

- [Chat、模型 API 与子智能体](docs/API_CHAT_V1_20261017.md)
- [一次实际的 Chat → Sub → Work 验收记录](docs/ROAGENT_FORMAL_USER_JOURNEY_ACCEPTANCE_20261017.md)
- [Runtime Core 如何记录任务状态与资源归属](docs/RUNTIME_V1_SPEC.md)
