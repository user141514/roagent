"""Bounded live OMP RPC turn diagnosis using an existing credential source.

Prints event types and sanitized status, never tokens or private account details.
One fixed minimal prompt; no tools, extensions, or session persistence.
"""
from roagent.omp_rpc import OmpRpcSession, OmpRpcError
import time

def main():
    session=OmpRpcSession()
    try:
        selected=session.request("set_model",timeout=45,provider="deepseek",modelId="deepseek-flash")
        print("MODEL",selected.get("provider"),selected.get("id"),flush=True)
        session.request("set_auto_retry", timeout=15, enabled=False)
        print("AUTO_RETRY=DISABLED_IN_CHILD_ONLY",flush=True)
        request=session.send("prompt",message="Reply exactly ROAGENT_OMP_DIAG_OK.")
        ack=False
        terminal=False
        counts={}
        begin=time.monotonic()
        until=begin+90
        while time.monotonic()<until:
            try:
                packet=session.next(min(15,until-time.monotonic()))
            except OmpRpcError as e:
                print("NO_EVENT",round(time.monotonic()-begin,1),str(e),flush=True)
                continue
            kind=packet.get("type","unknown")
            counts[kind]=counts.get(kind,0)+1
            if kind=="response" and packet.get("id")==request:
                ack=packet.get("success") is True
                print("PROMPT_ACK",ack,"after",round(time.monotonic()-begin,1),"s", "command",packet.get("command"),"error_type", bool(packet.get("error")),flush=True)
            elif kind=="extension_ui_request":
                print("UNEXPECTED_INTERACTION",packet.get("method"),flush=True)
                break
            elif kind in {"agent_end","message_end","message_start","turn_end","auto_retry_start"}:
                parts=packet.get("messages") or []
                one=packet.get("message")
                if isinstance(one,dict): parts=[one]+parts
                stops=[x.get("stopReason") for x in parts if isinstance(x,dict) and x.get("role")=="assistant"]
                errors=[x.get("errorMessage","") for x in parts if isinstance(x,dict) and x.get("role")=="assistant"]
                codes=[str(code) for code in ("400","401","403","404","429","500","502","503") if any(code in str(x) for x in errors)]
                print("EVENT",kind,"at",round(time.monotonic()-begin,1),"s", "stopReasons",stops,"errorCodes",codes,"errorLengths",[len(str(x)) for x in errors],flush=True)
                if kind=="agent_end":terminal=True
            if ack and terminal:
                break
        print("SUMMARY",counts,"ack",ack,"terminal",terminal,flush=True)
        if ack and terminal:
            answer=session.request("get_last_assistant_text",timeout=15).get("text")
            print("OUTPUT",repr(answer[:150]) if isinstance(answer,str) else None,flush=True)
    finally:
        session.close()

if __name__=="__main__":
    main()
