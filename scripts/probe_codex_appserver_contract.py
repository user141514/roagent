"""Read-only, bounded Codex App Server protocol inspection.

Uses installed Codex login without dumping identity or tokens.
thread/start uses read-only, never approves actions; does not run a model.
"""
from __future__ import annotations
import json
import os
from roagent.codex_auth import _RpcSession

def main():
    s=_RpcSession()
    try:
        s.initialize()
        for method, params in [
            ("account/read", {"refreshToken":False}),
            ("model/list", {"limit":100}),
            ("thread/start", {"cwd":os.getcwd(),"sandbox":"read-only",
                              "approvalPolicy":"never","ephemeral":True}),
        ]:
            try:
                result=s.call(method,params,timeout=32)
                if method=="account/read":
                    a=result.get("account") or {}
                    print("ACCOUNT type",a.get("type"),"only; no identity output",flush=True)
                elif method=="model/list":
                    items=result.get("data") or result.get("models") or []
                    print("MODEL keys",sorted(result.keys()),"count",len(items),flush=True)
                    print("MODEL IDs",[x.get("id") or x.get("model") for x in items[:14]
                          if isinstance(x,dict)],flush=True)
                else:
                    print("THREAD/START SHAPE",json.dumps({
                        "keys": sorted(result.keys()),
                        "sandbox":result.get("sandbox"),
                        "approvalPolicy":result.get("approvalPolicy"),
                        "threadFields":sorted((result.get("thread") or {}).keys()),
                        "threadIdPresent":bool((result.get("thread") or {}).get("id")),
                    },ensure_ascii=False),flush=True)
            except Exception as e:
                print("FAIL",method,type(e).__name__,str(e)[:160],flush=True)
    finally:
        s.close()
if __name__=="__main__":
    main()
