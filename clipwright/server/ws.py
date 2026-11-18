"""WebSocket hub: fan-out of server messages and intake of browser ui reports.

`Hub.publish(message)` is synchronous and safe to call from any code running on
the event loop (the store, jobs, services). Each connection has its own queue
drained by a sender task, so one slow browser never blocks a command.
Worker threads must hop onto the loop first (see core/jobs.py).
"""

import asyncio
import json
import math

from starlette.websockets import WebSocket, WebSocketDisconnect

QUEUE_LIMIT = 256   # a client this far behind is dropped; it reconnects and gets a fresh hello


class Hub:
    def __init__(self):
        self.queues = set()

    def publish(self, message):
        text = json.dumps(message, separators=(",", ":"))
        for queue in list(self.queues):
            try:
                queue.put_nowait(text)
            except asyncio.QueueFull:
                self.queues.discard(queue)
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait(None)  # tells the sender to close

    async def serve(self, websocket: WebSocket, store):
        await websocket.accept()
        queue = asyncio.Queue(maxsize=QUEUE_LIMIT + 1)
        # The hello is the queue's first item and the queue is registered in the same
        # synchronous step, so nothing published while it is being sent can be lost.
        queue.put_nowait(json.dumps({"type": "hello", **store.state()}, separators=(",", ":")))
        self.queues.add(queue)
        sender = asyncio.create_task(_drain(websocket, queue))
        try:
            while True:
                message = await websocket.receive_json()
                if isinstance(message, dict) and message.get("type") == "ui_state":
                    store.set_ui(clean_ui_report(message.get("ui")), source="gui", broadcast=False)
        except (WebSocketDisconnect, RuntimeError, ValueError):
            pass
        finally:
            self.queues.discard(queue)
            sender.cancel()


async def _drain(websocket, queue):
    try:
        while True:
            text = await queue.get()
            if text is None:
                await websocket.close(code=1013)
                return
            await websocket.send_text(text)
    except Exception:  # connection gone; the receive loop cleans up
        return


def clean_ui_report(ui):
    """Keep only well-formed fields of a browser `ui_state` report."""
    clean = {}
    if not isinstance(ui, dict):
        return clean
    playhead = ui.get("playhead")
    if isinstance(playhead, (int, float)) and not isinstance(playhead, bool) and math.isfinite(playhead):
        clean["playhead"] = max(0.0, float(playhead))
    if isinstance(ui.get("playing"), bool):
        clean["playing"] = ui["playing"]
    selection = ui.get("selection")
    if isinstance(selection, list) and all(isinstance(s, str) for s in selection):
        clean["selection"] = selection[:1000]
    return clean
