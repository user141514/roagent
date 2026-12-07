"""Streaming/read-only transport for the existing native Chat state owner."""
from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from typing import Any

from fastapi import HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from .chat_providers import ProviderError
from .chat_store import ChatError
from .native_chat_model import ModelSDK


async def event_frames(owner: Any, conversation: str, after: int, disconnected: Any):
    """Persistent cursor replay. Closing this iterator NEVER stops a Chat worker."""
    cursor = after
    heartbeat = time.monotonic()
    while not await disconnected():
        rows = await asyncio.to_thread(owner.events, conversation, cursor)
        for row in rows:
            if row["seq"] <= cursor:
                continue
            cursor = row["seq"]
            yield f"id: {cursor}\nevent: chat\ndata: {json.dumps(row, ensure_ascii=False)}\n\n"
        if not rows:
            if time.monotonic() - heartbeat >= 5:
                heartbeat = time.monotonic()
                yield ": heartbeat\n\n"
            await asyncio.sleep(.15)


def register_native_chat_routes(app: Any, guard: Any) -> None:
    cache: dict[str, Any] = {}
    cache_lock = threading.Lock()

    @app.get("/studio/chat/native/models")
    def native_models(request: Request) -> dict:
        guard(request, key_required=True)
        with cache_lock:
            if cache.get("expires", 0) > time.monotonic():
                return cache["data"]
            worker = None
            try:
                worker = ModelSDK()
                value = worker.catalog(os.getcwd())
            except ProviderError as error:
                value = {"available": False, "models": [], "error_code": error.code,
                         "transport": "native_model_sdk"}
            finally:
                if worker:
                    worker.close()
            cache.update(data=value, expires=time.monotonic() + 60)
            return value

    @app.get("/studio/chat/conversations/{conversation_id}/stream")
    async def chat_stream(conversation_id: str, request: Request,
                          after: int = Query(0, ge=0)) -> StreamingResponse:
        guard(request, key_required=True)
        owner = request.app.state.chat_runtime
        try:
            await asyncio.to_thread(owner.events, conversation_id, after)
        except ChatError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        return StreamingResponse(
            event_frames(owner, conversation_id, after, request.is_disconnected),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no",
                     "X-RoAgent-Stream-Version": "1"},
        )
