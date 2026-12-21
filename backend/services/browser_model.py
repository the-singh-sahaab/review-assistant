"""Route prompts to the requesting tab's WebGPU engine, never to another session."""
import asyncio
from uuid import uuid4

from fastapi import WebSocket, WebSocketDisconnect

from backend.config import settings
from backend.pilot import identity, verify

NAME = 'Browser · Qwen 2.5 1.5B'
channels = {}


class ModelError(Exception):
    pass


async def connect(socket: WebSocket):
    if not settings.pilot or socket.headers.get('origin') != settings.app_origin:
        await socket.close()
        return
    await socket.accept()
    try:
        auth = await asyncio.wait_for(socket.receive_json(), 12)
        key = (await verify(auth['token']), str(auth['tab']))
    except Exception:
        await socket.close(code=1008)
        return
    pending = {}
    channels[key] = (socket, pending, asyncio.Lock())
    try:
        await socket.send_json({'ready': True})
        while True:
            message = await socket.receive_json()
            queue = pending.get(message.get('id'))
            if queue:
                await queue.put(message)
    except WebSocketDisconnect:
        pass
    finally:
        if channels.get(key, (None,))[0] is socket:
            channels.pop(key)
        for queue in pending.values():
            if not queue.full():
                queue.put_nowait({'error': True})


async def generate(messages, schema=None):
    caller = identity.get()
    channel = channels.get((caller.user, caller.tab))
    if not channel:
        raise ModelError('Browser model disconnected. Reconnect in settings or choose a hosted model.')
    socket, pending, lock = channel
    job = uuid4().hex
    queue = pending[job] = asyncio.Queue(maxsize=64)
    try:
        async with lock:
            await socket.send_json({'id': job, 'messages': messages, 'schema': schema})
            size = 0
            while True:
                item = await asyncio.wait_for(queue.get(), 180)
                if item.get('error'):
                    raise ModelError('Browser generation failed. Check WebGPU support or choose a hosted model.')
                if item.get('done'):
                    return
                token = item.get('token')
                if not isinstance(token, str) or size + len(token) > 32000:
                    raise ModelError('Invalid browser model response.')
                size += len(token)
                yield token
    except (TimeoutError, WebSocketDisconnect, RuntimeError) as exc:
        raise ModelError('Browser model disconnected or timed out.') from exc
    finally:
        pending.pop(job, None)
