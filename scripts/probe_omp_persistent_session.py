"""No-model OMP persistence probe for the proposed RoAgent Chat shell.

This creates only isolated temporary session files. It sends get_state
and open_session; never prompt, login, tools, or paid model requests.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from roagent.omp_rpc import OmpRpcSession


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="roagent-omp-persist-check-") as root:
        directory = str(Path(root).resolve())
        observed = []
        for attempt in (1, 2):
            session = OmpRpcSession(cwd=str(Path.cwd()), session_dir=directory)
            try:
                state = session.request("get_state", timeout=25)
                initial_file = state.get("sessionFile")
                opened = session.request("open_session", timeout=25, sessionDir=directory)
                final_state = session.request("get_state", timeout=25)
                file_path = final_state.get("sessionFile")
                assert isinstance(file_path, str), "OMP did not expose persistent session file"
                assert Path(file_path).resolve().is_relative_to(Path(directory).resolve()), (
                    "OMP session escaped its isolated directory"
                )
                assert opened.get("cancelled") is False
                assert opened.get("sessionId") == final_state.get("sessionId")
                observed.append({
                    "attempt": attempt,
                    "session_file_is_isolated": True,
                    "opened_session": True,
                    "resumed": opened.get("resumed"),
                    "recorded_user_messages": final_state.get("messageCount"),
                    "initial_file_existed": bool(initial_file),
                })
            finally:
                session.close()
        for item in observed:
            print(item)
        print("OMP_PERSISTENT_RPC_NO_MODEL=PASS")


if __name__ == "__main__":
    main()
