"""PC2 local, explicitly created PTY sessions for the RoAgent Studio.

This is NOT a Runtime Task/Lease/Worktree Claim writer. A terminal is a
user-initiated OS shell and may execute arbitrary commands typed by the user.
The HTTP adapter must enforce loopback-only, same-origin and a session token.
No external Orca daemon, Tailscale listener or implicit agent launch is used.
"""

from __future__ import annotations

import os
import threading
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from .codex_network import codex_child_environment
from .local_agents import agent_command_present
from .local_git import observe_local_git
from .orca_inventory import observe_orca_inventory

MAX_TERMINALS = 8
MAX_OUTPUT = 160_000


def _terminal_child_environment(preset: str) -> dict[str, str]:
    """Remove only Codex-runtime PowerShell module injection from owned PTYs.

    An inherited PSModulePath can prefer a copied, untrusted PSReadLine module
    under ~/.cache/codex-runtimes. Its publisher prompt blocks PowerShell's
    interactive startup, leaving a seemingly created but unusable Work tab.
    Keep all other inherited module locations and the Codex child proxy.
    Never change the user's environment or the system execution policy.
    """
    result = codex_child_environment() if preset == "codex" else dict(os.environ)
    root = os.path.normcase(
        os.path.normpath(os.path.join(os.path.expanduser("~"), ".cache", "codex-runtimes"))
    )
    for key, value in list(result.items()):
        if key.casefold() != "psmodulepath":
            continue
        safe = []
        for candidate in value.split(os.pathsep):
            location = os.path.normcase(os.path.normpath(candidate))
            if location != root and not location.startswith(root + os.sep):
                safe.append(candidate)
        if len(safe) == len(value.split(os.pathsep)):
            continue
        if safe:
            result[key] = os.pathsep.join(safe)
        else:
            result.pop(key, None)
    return result


def _powershell_launch_command(worktree: str) -> str:
    """Force the verified checkout inside the shell, not only ConPTY cwd.

    Some Windows PTY hosts spawn powershell.exe in their *parent* working
    directory despite the PTY cwd argument. Literal PowerShell quoting makes
    spaces, single quotes and shell metacharacters in Git paths non-executable.
    """
    escaped = worktree.replace("'", "''")
    script = f"Set-Location -LiteralPath '{escaped}'"
    return (
        r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
        ' -NoLogo -NoProfile -NoExit -Command "' + script + '"'
    )


class TerminalError(Exception):
    """User-visible terminal session error; never a Runtime task state change."""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _canonical(value: str) -> str:
    return os.path.normcase(os.path.realpath(value))


def allowed_worktree_paths() -> set[str]:
    """Source allowlist; seeing a path alone is not a Runtime ResourceClaim."""
    allowed: set[str] = set()
    git = observe_local_git()
    if git["available"]:
        for entry in git["worktrees"]:
            allowed.add(_canonical(entry["path"]))
    orca = observe_orca_inventory()
    if orca["reachable"] and "worktrees:timeout" not in orca["problems"]:
        for entry in orca["worktrees"]:
            if entry["host_id"] == "local" and not entry["is_archived"]:
                allowed.add(_canonical(entry["path"]))
    return allowed


def verified_worktree(value: str, allowlist: set[str] | None = None) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 2048:
        raise TerminalError("工作树路径无效")
    # Reject UNC/network roots: terminals are deliberately confined to local
    # Windows checkouts, never paths that may execute across a network share.
    if value.strip().startswith(("\\\\", "//")):
        raise TerminalError("终端仅支持本机磁盘上的工作树")
    resolved = _canonical(value)
    if not Path(resolved).is_dir():
        raise TerminalError("工作树目录已不存在")

    # The common case is a directly selected real Git checkout. Checking it
    # first avoids waiting for Orca's CLI status+inventory on every new tab,
    # especially while the Orca daemon is offline.
    if allowlist is None:
        observed = observe_local_git(root=Path(resolved))
        if observed["available"] and any(
            _canonical(item["path"]) == resolved for item in observed["worktrees"]
        ):
            return resolved

    known = allowlist if allowlist is not None else allowed_worktree_paths()
    if resolved not in known:
        raise TerminalError("工作树不在本机已验证的 Git/Orca 目录中")
    return resolved


@dataclass
class TerminalSession:
    terminal_id: str
    worktree: str
    title: str
    preset: Literal["powershell", "codex", "claude"]
    created_at: str
    pty: Any
    started: bool = True
    _chunks: deque[str] = field(default_factory=deque)
    _length: int = 0
    _base: int = 0
    _cursor: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def snapshot(self) -> dict[str, Any]:
        return {
            "terminal_id": self.terminal_id,
            "worktree": self.worktree,
            "title": self.title,
            "preset": self.preset,
            "created_at": self.created_at,
            "running": self.pty.isalive(),
            "process_id": getattr(self.pty, "pid", None),
        }

    def append(self, chunk: str) -> None:
        if not chunk:
            return
        with self._lock:
            self._chunks.append(chunk)
            self._length += len(chunk)
            self._cursor += len(chunk)
            while self._length > MAX_OUTPUT and self._chunks:
                removed = self._chunks.popleft()
                self._length -= len(removed)
                self._base += len(removed)

    def read(self, cursor: int, *, limit: int = 65536) -> dict[str, Any]:
        if cursor < 0:
            raise TerminalError("输出游标无效")
        with self._lock:
            start = max(self._base, cursor)
            raw = "".join(self._chunks)
            offset = start - self._base
            text = raw[offset : offset + limit]
            return {
                "terminal_id": self.terminal_id,
                "cursor": start + len(text),
                "output": text,
                "truncated": cursor < self._base,
                "running": self.pty.isalive(),
            }

    def send(self, text: str) -> None:
        if not self.pty.isalive():
            raise TerminalError("终端进程已退出")
        if not text or len(text) > 4096:
            raise TerminalError("单次终端输入必须为 1–4096 字符")
        self.pty.write(text)

    def resize(self, cols: int, rows: int) -> None:
        if not 20 <= cols <= 320 or not 5 <= rows <= 120:
            raise TerminalError("终端尺寸超出允许范围")
        if self.pty.isalive():
            self.pty.setwinsize(rows, cols)

    def terminate(self) -> None:
        if self.pty.isalive():
            self.pty.terminate(force=True)


class LocalTerminalManager:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._sessions: dict[str, TerminalSession] = {}
        # One manager incarnation owns each accepted request key. Tombstones
        # remain after close so a delayed duplicate cannot launch a new PTY.
        self._requests: dict[str, tuple[str, str, int, int, str]] = {}

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            return [x.snapshot() for x in self._sessions.values()]

    def get(self, terminal_id: str) -> TerminalSession:
        with self._lock:
            found = self._sessions.get(terminal_id)
        if found is None:
            raise TerminalError("终端不存在或已关闭")
        return found

    @staticmethod
    def _read_loop(session: TerminalSession) -> None:
        while True:
            try:
                chunk = session.pty.read(4096)
                if chunk:
                    session.append(chunk)
                elif not session.pty.isalive():
                    return
            except (EOFError, OSError):
                return
            except Exception:
                # A native PTY read error cannot change Runtime Task status.
                return

    def create(
        self,
        *,
        worktree: str,
        preset: Literal["powershell", "codex", "claude"] = "powershell",
        cols: int = 100,
        rows: int = 30,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if preset not in ("powershell", "codex", "claude"):
            raise TerminalError("未知的终端启动类型")
        if preset in ("codex", "claude") and not agent_command_present(preset):
            raise TerminalError("所选智能体 CLI 未在本机安装或未加入 PATH")
        if not 20 <= cols <= 320 or not 5 <= rows <= 120:
            raise TerminalError("终端尺寸超出允许范围")
        directory = verified_worktree(worktree)
        with self._lock:
            if request_id is not None:
                bound = self._requests.get(request_id)
                if bound is not None:
                    old_root, old_preset, old_cols, old_rows, old_id = bound
                    if (old_root, old_preset, old_cols, old_rows) != (
                        directory, preset, cols, rows,
                    ):
                        raise TerminalError("相同终端请求 ID 对应不同工作树或参数")
                    existing = self._sessions.get(old_id)
                    if existing is None:
                        raise TerminalError("原终端已关闭，不能用旧请求 ID 再次启动")
                    return existing.snapshot()
            if len(self._sessions) >= MAX_TERMINALS:
                raise TerminalError("最多只能同时管理 8 个终端，请关闭不用的会话")
            try:
                from winpty import PtyProcess
            except ImportError as error:
                raise TerminalError("Windows PTY 运行依赖未安装") from error

            # No startup command is supplied by the HTTP request.
            command = _powershell_launch_command(directory)
            if not Path(command.split(" -")[0]).exists():
                raise TerminalError("Windows PowerShell 不存在")
            try:
                pty = PtyProcess.spawn(
                    command,
                    cwd=directory,
                    dimensions=(rows, cols),
                    env=_terminal_child_environment(preset),
                )
            except (OSError, RuntimeError) as error:
                raise TerminalError("未能创建 Windows PTY") from error
            terminal_id = "term_" + uuid4().hex
            session = TerminalSession(
                terminal_id=terminal_id,
                worktree=directory,
                title={"powershell": "PowerShell", "codex": "Codex", "claude": "Claude"}[preset],
                preset=preset,
                created_at=_now(),
                pty=pty,
            )
            self._sessions[terminal_id] = session
            if request_id is not None:
                self._requests[request_id] = (directory, preset, cols, rows, terminal_id)

        reader = threading.Thread(
            target=self._read_loop,
            args=(session,),
            name=f"RoAgentPTY-{terminal_id[-6:]}",
            daemon=True,
        )
        reader.start()
        if preset != "powershell":
            # Codex 0.160.1 on elevated Windows sessions refuses its shared
            # daemon. The supported --no-daemon switch works in CMD/ConPTY.
            command = "codex --no-daemon" if preset == "codex" else "claude"
            session.send(command + "\r")
        return session.snapshot()

    def rename(self, terminal_id: str, title: str) -> dict[str, Any]:
        if not isinstance(title, str) or not 1 <= len(title.strip()) <= 75:
            raise TerminalError("终端标题长度必须为 1–75")
        session = self.get(terminal_id)
        session.title = title.strip()
        return session.snapshot()

    def close(self, terminal_id: str) -> None:
        with self._lock:
            session = self._sessions.pop(terminal_id, None)
        if session is None:
            raise TerminalError("终端不存在或已关闭")
        session.terminate()

    def shutdown(self) -> None:
        with self._lock:
            values = list(self._sessions.values())
            self._sessions.clear()
        for session in values:
            session.terminate()
