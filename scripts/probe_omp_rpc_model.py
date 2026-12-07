"""Read-only OMP model-selection RPC contract probe. No model prompt and no auth mutation."""
from roagent.omp_rpc import OmpRpcSession
import time

def main():
    session = OmpRpcSession()
    try:
        for command, args in [
            ("get_state", {}),
            ("get_available_models", {}),
            ("set_model", {"provider": "deepseek", "modelId": "deepseek-flash"}),
            ("get_state", {}),
        ]:
            started=time.monotonic()
            print("BEGIN", command, flush=True)
            try:
                data=session.request(command,timeout=50,**args)
            except Exception as e:
                print("FAIL", command, type(e).__name__, str(e), flush=True)
                raise
            elapsed=round(time.monotonic()-started,2)
            if command=="get_state":
                selected=data.get("model") or {}
                print("OK",command,elapsed,selected.get("provider"),selected.get("id"),flush=True)
            elif command=="get_available_models":
                print("OK",command,elapsed,"count",len(data.get("models",[])),flush=True)
            else:
                print("OK",command,elapsed,data.get("provider"),data.get("id"),flush=True)
    finally:
        session.close()

if __name__=="__main__":
    main()
