"""OMP as the execution owner: persistent RPC transport smoke, never prompt a model.

The existing ephemeral auth/legacy adapter must keep its old behavior.
"""
from __future__ import annotations

from roagent import omp_rpc


def test_persistent_rpc_mode_keeps_omp_session_authority(monkeypatch, tmp_path):
    launches = []

    class FakeProcess:
        stdin = None
        stdout = []
        def __init__(self, args, **kwargs):
            launches.append((args, kwargs))
            self.alive = True
        def poll(self):
            return None if self.alive else 0
        def terminate(self):
            self.alive = False
        def wait(self, timeout=None):
            return 0

    monkeypatch.setattr(omp_rpc, "_omp_command", lambda: ["bun.exe", "omp-cli.js"])
    directory = tmp_path / "omp-owned" / "conversation"
    session = omp_rpc.OmpRpcSession(
        cwd=str(tmp_path),
        session_dir=str(directory),
        popen_factory=FakeProcess,
    )
    try:
        args = launches[0][0]
        assert "--mode" in args and "rpc" in args
        assert "--no-tools" in args and "--no-extensions" in args
        assert "--no-skills" in args and "--no-rules" in args
        assert "--no-session" not in args
        assert "--session-dir" in args
        assert args[args.index("--session-dir") + 1] == str(directory.resolve())
        assert "--no-ui" in args
    finally:
        session.close()


def test_default_rpc_probe_stays_ephemeral(monkeypatch, tmp_path):
    args = []

    class FakeProcess:
        stdin = None
        stdout = []
        def __init__(self, argv, **kwargs):
            args.extend(argv)
            self.alive = True
        def poll(self):
            return None if self.alive else 0
        def terminate(self):
            self.alive = False
        def wait(self, timeout=None):
            return 0

    monkeypatch.setattr(omp_rpc, "_omp_command", lambda: ["bun.exe", "omp-cli.js"])
    session = omp_rpc.OmpRpcSession(cwd=str(tmp_path), popen_factory=FakeProcess)
    try:
        assert "--no-session" in args
        assert "--session-dir" not in args
    finally:
        session.close()
