from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path


def _bool_env(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None or value == "":
        return default
    return value.lower() in {"1", "true", "yes", "y", "on"}


def _int_env(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None or value == "":
        return default
    return int(value)


def _path_env(name: str, default: str | None) -> Path | None:
    value = os.getenv(name)
    if value is None or value == "":
        value = default
    if value is None:
        return None
    return Path(value).expanduser().resolve()


def _optional_str_env(name: str) -> str | None:
    value = os.getenv(name)
    if value is None:
        return None
    value = value.strip()
    if value == "" or value.lower() in {"none", "null", "false"}:
        return None
    return value


@dataclass(frozen=True)
class Config:
    host: str
    port: int
    bot_aliases: tuple[str, ...]
    ws_path: str
    access_token: str | None
    log_level: int
    jm_download_dir: Path
    jm_zip_dir: Path
    jm_work_dir: Path
    onebot_upload_dir: Path | None
    jm_client_impl: str
    jm_proxy: str | None
    jm_avs_cookie: str | None
    jm_image_threads: int
    jm_photo_threads: int
    jm_download_concurrency: int
    delete_images_after_zip: bool
    upload_timeout_seconds: int
    jm_pdf_password: str

    @classmethod
    def from_env(cls) -> "Config":
        ws_path = os.getenv("ONEBOT_WS_PATH", "/onebot/v11/ws")
        if not ws_path.startswith("/"):
            ws_path = f"/{ws_path}"

        log_level_name = os.getenv("LOG_LEVEL", "INFO").upper()
        log_level = getattr(logging, log_level_name, logging.INFO)

        config = cls(
            host=os.getenv("BOT_HOST", "0.0.0.0"),
            port=_int_env("BOT_PORT", 8080),
            bot_aliases=_aliases_env("BOT_ALIASES"),
            ws_path=ws_path.rstrip("/") or "/",
            access_token=_optional_str_env("ONEBOT_ACCESS_TOKEN"),
            log_level=log_level,
            jm_download_dir=_path_env("JM_DOWNLOAD_DIR", "storage/downloads") or Path("storage/downloads").resolve(),
            jm_zip_dir=_path_env("JM_ZIP_DIR", "storage/zips") or Path("storage/zips").resolve(),
            jm_work_dir=_path_env("JM_WORK_DIR", "storage/work") or Path("storage/work").resolve(),
            onebot_upload_dir=_path_env("ONEBOT_UPLOAD_DIR", None),
            jm_client_impl=os.getenv("JM_CLIENT_IMPL", "api").strip() or "api",
            jm_proxy=_optional_str_env("JM_PROXY"),
            jm_avs_cookie=_optional_str_env("JM_AVS_COOKIE"),
            jm_image_threads=max(1, _int_env("JM_IMAGE_THREADS", 16)),
            jm_photo_threads=max(1, _int_env("JM_PHOTO_THREADS", 4)),
            jm_download_concurrency=max(1, _int_env("JM_DOWNLOAD_CONCURRENCY", 1)),
            delete_images_after_zip=_bool_env(
                "JM_DELETE_IMAGES_AFTER_PDF",
                _bool_env("JM_DELETE_IMAGES_AFTER_ZIP", True),
            ),
            upload_timeout_seconds=max(30, _int_env("ONEBOT_UPLOAD_TIMEOUT_SECONDS", 1800)),
            jm_pdf_password=os.getenv("JM_PDF_PASSWORD", "jm").strip() or "jm",
        )
        config.ensure_dirs()
        return config

    def ensure_dirs(self) -> None:
        self.jm_download_dir.mkdir(parents=True, exist_ok=True)
        self.jm_zip_dir.mkdir(parents=True, exist_ok=True)
        self.jm_work_dir.mkdir(parents=True, exist_ok=True)


def _aliases_env(name: str) -> tuple[str, ...]:
    value = os.getenv(name, "")
    aliases = [item.strip() for item in value.split(",")]
    return tuple(alias for alias in aliases if alias)
