from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import Awaitable, Callable
from http import HTTPStatus
from typing import Any
from urllib.parse import parse_qs, urlparse

from websockets.exceptions import ConnectionClosed
from websockets.server import WebSocketServer, WebSocketServerProtocol, serve

from .config import Config

logger = logging.getLogger(__name__)

EventHandler = Callable[["OneBotConnection", dict[str, Any]], Awaitable[None]]


class OneBotActionError(RuntimeError):
    def __init__(self, action: str, response: dict[str, Any]) -> None:
        self.action = action
        self.response = response
        message = response.get("message") or response.get("wording") or response
        super().__init__(f"{action} failed: {message}")


class OneBotConnection:
    def __init__(self, websocket: WebSocketServerProtocol) -> None:
        self._websocket = websocket
        self._pending: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._send_lock = asyncio.Lock()

    async def call(self, action: str, params: dict[str, Any], timeout: int = 30) -> dict[str, Any]:
        echo = f"{action}:{uuid.uuid4().hex}"
        loop = asyncio.get_running_loop()
        future: asyncio.Future[dict[str, Any]] = loop.create_future()
        self._pending[echo] = future

        payload = {
            "action": action,
            "params": params,
            "echo": echo,
        }

        try:
            async with self._send_lock:
                await self._websocket.send(json.dumps(payload, ensure_ascii=False))
            response = await asyncio.wait_for(future, timeout=timeout)
        finally:
            self._pending.pop(echo, None)

        if response.get("status") != "ok" or response.get("retcode") not in (0, None):
            raise OneBotActionError(action, response)
        return response

    def resolve_response(self, message: dict[str, Any]) -> bool:
        echo = message.get("echo")
        if not echo:
            return False

        future = self._pending.get(str(echo))
        if future is None or future.done():
            return False

        future.set_result(message)
        return True


class OneBotServer:
    def __init__(self, config: Config, event_handler: EventHandler) -> None:
        self._config = config
        self._event_handler = event_handler
        self._server: WebSocketServer | None = None
        self._tasks: set[asyncio.Task[None]] = set()

    async def __aenter__(self) -> "OneBotServer":
        self._server = await serve(
            self._handler,
            self._config.host,
            self._config.port,
            process_request=self._process_request,
            ping_interval=30,
            ping_timeout=30,
        )
        logger.info(
            "OneBot reverse WebSocket listening on ws://%s:%s%s",
            self._config.host,
            self._config.port,
            self._config.ws_path,
        )
        return self

    async def __aexit__(self, exc_type: object, exc: object, tb: object) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
        for task in self._tasks:
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)

    async def _handler(self, websocket: WebSocketServerProtocol) -> None:
        conn = OneBotConnection(websocket)
        logger.info("OneBot connected from %s", websocket.remote_address)
        try:
            async for raw in websocket:
                await self._dispatch_raw(conn, raw)
        except ConnectionClosed:
            logger.info("OneBot disconnected from %s", websocket.remote_address)

    async def _dispatch_raw(self, conn: OneBotConnection, raw: str | bytes) -> None:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            logger.warning("ignored invalid json payload")
            return

        if not isinstance(data, dict):
            return
        if conn.resolve_response(data):
            return
        if "post_type" not in data:
            return

        task = asyncio.create_task(self._event_handler(conn, data))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _process_request(self, path: str, headers: Any) -> tuple[HTTPStatus, list[tuple[str, str]], bytes] | None:
        parsed = urlparse(path)
        request_path = parsed.path.rstrip("/") or "/"
        expected_path = self._config.ws_path.rstrip("/") or "/"
        if request_path != expected_path:
            return (
                HTTPStatus.NOT_FOUND,
                [("Content-Type", "text/plain; charset=utf-8")],
                b"not found",
            )

        if self._config.access_token is None:
            return None

        auth = headers.get("Authorization", "")
        query_token = parse_qs(parsed.query).get("access_token", [""])[0]
        expected_bearer = f"Bearer {self._config.access_token}"
        if auth == expected_bearer or query_token == self._config.access_token:
            return None

        return (
            HTTPStatus.UNAUTHORIZED,
            [("Content-Type", "text/plain; charset=utf-8")],
            b"unauthorized",
        )
