"""One bounded real Codex CLI Chat smoke: read-only, explicit model, no file writes."""
from roagent.chat_providers import CodexChatProvider, ProviderError
from pathlib import Path
import time

def main():
    chosen="codex/gpt-5.6-luna"
    deltas=[]
    worker=CodexChatProvider()
    start=time.monotonic()
    print("MODEL",chosen,"MODE=read-only ephemeral",flush=True)
    try:
        output=worker.generate(
            worktree=str(Path.cwd()),model=chosen,
            text="Reply with only ROAGENT_CODEX_SMOKE_OK.",
            history=[],thread_id=None,on_delta=deltas.append,
            on_thread=lambda _:None)
        print("STATUS=completed", "SECONDS",round(time.monotonic()-start,1),
              "TEXT",repr(output[:160]),"DELTA_COUNT",len(deltas),flush=True)
    except (ProviderError,Exception) as exc:
        print("STATUS=not_completed", "SECONDS",round(time.monotonic()-start,1),
              "TYPE",type(exc).__name__,
              "CODE",getattr(exc,"code","unknown"),flush=True)
        raise
    finally:
        worker.close()

if __name__=="__main__":main()
