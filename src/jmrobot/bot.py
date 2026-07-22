from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import Config
from .downloader import AlbumPackage, AlbumSearchResult, JmAlbumDownloader
from .message import JmCommand, contains_jm_command, cq_at, parse_jm_request
from .onebot import OneBotActionError, OneBotConnection

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class GroupRequest:
    group_id: int
    user_id: int
    command: JmCommand


class JmRobot:
    def __init__(self, config: Config) -> None:
        self._config = config
        self._downloader = JmAlbumDownloader(config)
        self._jobs: set[asyncio.Task[None]] = set()

    async def handle_event(self, conn: OneBotConnection, event: dict[str, Any]) -> None:
        request = self._parse_group_request(event)
        if request is None:
            return

        task = asyncio.create_task(self._handle_request(conn, request))
        self._jobs.add(task)
        task.add_done_callback(self._jobs.discard)

    def _parse_group_request(self, event: dict[str, Any]) -> GroupRequest | None:
        if event.get("post_type") != "message":
            return None
        if event.get("message_type") != "group":
            return None

        self_id = str(event.get("self_id", ""))
        user_id = int(event.get("user_id", 0) or 0)
        if str(user_id) == self_id:
            return None

        command = parse_jm_request(
            message=event.get("message"),
            raw_message=str(event.get("raw_message", "")),
            self_id=self_id,
            bot_aliases=self._config.bot_aliases,
        )
        if command is None:
            if contains_jm_command(event.get("message"), str(event.get("raw_message", ""))):
                logger.info(
                    "ignored possible JM command group=%s user=%s self=%s aliases=%s raw=%r message=%r",
                    event.get("group_id"),
                    event.get("user_id"),
                    self_id,
                    self._config.bot_aliases,
                    event.get("raw_message", ""),
                    event.get("message"),
                )
            return None

        request_label = f"JM{command.album_id}" if command.album_id is not None else f"search={command.search_query!r}"
        logger.info(
            "accepted %s group=%s user=%s self=%s",
            request_label,
            event.get("group_id"),
            event.get("user_id"),
            self_id,
        )
        return GroupRequest(
            group_id=int(event["group_id"]),
            user_id=user_id,
            command=command,
        )

    async def _handle_request(self, conn: OneBotConnection, request: GroupRequest) -> None:
        prefix = cq_at(request.user_id)

        try:
            album_id, search_result = await self._resolve_album_id(conn, request, prefix)
            await self._send_group_text(
                conn,
                request.group_id,
                self._start_message(prefix, album_id, search_result),
            )

            package = await self._downloader.get_album_pdf(album_id)
            uploaded_name = await self._upload_package(conn, request.group_id, package)
            await self._send_group_text(
                conn,
                request.group_id,
                f"{prefix} JM{album_id} 已上传为群文件：{uploaded_name}（PDF 密码：{self._config.jm_pdf_password}）",
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("failed to process request %s", request.command)
            await self._send_group_text(
                conn,
                request.group_id,
                f"{prefix} 处理失败：{self._format_error(exc)}",
            )

    async def _resolve_album_id(
        self,
        conn: OneBotConnection,
        request: GroupRequest,
        prefix: str,
    ) -> tuple[str, AlbumSearchResult | None]:
        if request.command.album_id is not None:
            return request.command.album_id, None

        query = request.command.search_query
        if query is None:
            raise ValueError("empty JM command")

        await self._send_group_text(
            conn,
            request.group_id,
            f"{prefix} 已收到搜索：{query}，正在查找第一个匹配结果。",
        )
        search_result = await self._downloader.search_first_album(query)
        return search_result.album_id, search_result

    @staticmethod
    def _start_message(prefix: str, album_id: str, search_result: AlbumSearchResult | None) -> str:
        if search_result is None:
            return f"{prefix} 已收到 JM{album_id}，开始下载并合成加密 PDF。"

        title = f"《{search_result.title}》" if search_result.title else ""
        return f"{prefix} 搜索“{search_result.query}”匹配到 JM{album_id}{title}，开始下载并合成加密 PDF。"

    async def _send_group_text(
        self,
        conn: OneBotConnection,
        group_id: int,
        message: str,
    ) -> None:
        try:
            await conn.call(
                "send_group_msg",
                {"group_id": group_id, "message": message},
                timeout=30,
            )
        except OneBotActionError:
            logger.exception("failed to send group message to %s", group_id)

    async def _upload_group_file(
        self,
        conn: OneBotConnection,
        group_id: int,
        file_path: str,
        file_name: str,
    ) -> None:
        await conn.call(
            "upload_group_file",
            {
                "group_id": group_id,
                "file": file_path,
                "name": file_name,
                "folder": "/",
            },
            timeout=self._config.upload_timeout_seconds,
        )

    async def _upload_package(
        self,
        conn: OneBotConnection,
        group_id: int,
        package: AlbumPackage,
    ) -> str:
        file_path = self._to_onebot_path(package.path)
        try:
            await self._upload_group_file(
                conn,
                group_id=group_id,
                file_path=file_path,
                file_name=package.upload_name,
            )
            return package.upload_name
        except OneBotActionError as exc:
            if not self._should_retry_upload(exc):
                raise

        short_name = self._short_upload_name(package)
        if short_name != package.upload_name:
            try:
                logger.warning(
                    "retrying group file upload with short filename after rich media transfer failure: %s",
                    short_name,
                )
                await self._upload_group_file(
                    conn,
                    group_id=group_id,
                    file_path=file_path,
                    file_name=short_name,
                )
                return short_name
            except OneBotActionError as exc:
                if not self._should_retry_upload(exc):
                    raise

        retry_package = await self._downloader.make_upload_retry_package(package)
        retry_name = self._short_upload_name(retry_package)
        try:
            logger.warning(
                "retrying group file upload with mutated file copy after rich media transfer failure: %s",
                retry_package.path,
            )
            await self._upload_group_file(
                conn,
                group_id=group_id,
                file_path=self._to_onebot_path(retry_package.path),
                file_name=retry_name,
            )
            return retry_name
        finally:
            self._downloader.cleanup_upload_package(retry_package)

    def _to_onebot_path(self, path: Path) -> str:
        local_zip_dir = self._config.jm_zip_dir.resolve()
        upload_dir = self._config.onebot_upload_dir
        if upload_dir is None:
            return str(path.resolve())

        relative = path.resolve().relative_to(local_zip_dir)
        return str(upload_dir / relative)

    @staticmethod
    def _should_retry_upload(exc: OneBotActionError) -> bool:
        text = f"{exc} {exc.response!r}".lower()
        return "rich media transfer failed" in text

    @staticmethod
    def _short_upload_name(package: AlbumPackage) -> str:
        suffix = package.path.suffix or ".bin"
        return f"JM{package.album_id}{suffix}"

    @staticmethod
    def _format_error(exc: Exception) -> str:
        text = str(exc).strip()
        if not text:
            return exc.__class__.__name__
        return text[:180]
