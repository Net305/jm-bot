from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import Config
from .downloader import AlbumPackage, JmAlbumDownloader
from .message import cq_at, contains_jm_command, parse_jm_command
from .onebot import OneBotActionError, OneBotConnection

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class GroupRequest:
    group_id: int
    user_id: int
    album_id: str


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

        album_id = parse_jm_command(
            message=event.get("message"),
            raw_message=str(event.get("raw_message", "")),
            self_id=self_id,
            bot_aliases=self._config.bot_aliases,
        )
        if album_id is None:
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

        logger.info(
            "accepted JM%s group=%s user=%s self=%s",
            album_id,
            event.get("group_id"),
            event.get("user_id"),
            self_id,
        )
        return GroupRequest(
            group_id=int(event["group_id"]),
            user_id=user_id,
            album_id=album_id,
        )

    async def _handle_request(self, conn: OneBotConnection, request: GroupRequest) -> None:
        prefix = cq_at(request.user_id)
        await self._send_group_text(
            conn,
            request.group_id,
            f"{prefix} 已收到 JM{request.album_id}，开始下载并合成加密 PDF。",
        )

        try:
            package = await self._downloader.get_album_pdf(request.album_id)
            uploaded_name = await self._upload_package(conn, request.group_id, package)
            await self._send_group_text(
                conn,
                request.group_id,
                f"{prefix} JM{request.album_id} 已上传为群文件：{uploaded_name}（PDF 密码：{self._config.jm_pdf_password}）",
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("failed to process JM%s", request.album_id)
            await self._send_group_text(
                conn,
                request.group_id,
                f"{prefix} JM{request.album_id} 处理失败：{self._format_error(exc)}",
            )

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
        try:
            await self._upload_group_file(
                conn,
                group_id=group_id,
                file_path=self._to_onebot_path(package.path),
                file_name=package.upload_name,
            )
            return package.upload_name
        except OneBotActionError as exc:
            if not self._should_retry_upload(exc):
                raise

            retry_package = await self._downloader.make_upload_retry_package(package)
            logger.warning(
                "retrying group file upload with mutated file copy after rich media transfer failure: %s",
                retry_package.path,
            )
            await self._upload_group_file(
                conn,
                group_id=group_id,
                file_path=self._to_onebot_path(retry_package.path),
                file_name=retry_package.upload_name,
            )
            return retry_package.upload_name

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
    def _format_error(exc: Exception) -> str:
        text = str(exc).strip()
        if not text:
            return exc.__class__.__name__
        return text[:180]
