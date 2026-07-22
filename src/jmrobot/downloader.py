from __future__ import annotations

import asyncio
import json
import logging
import re
import shutil
import time
import uuid
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .config import Config
from .utils import sanitize_filename

logger = logging.getLogger(__name__)

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff"}


@dataclass(frozen=True)
class AlbumPackage:
    album_id: str
    path: Path
    upload_name: str
    title: str | None = None


@dataclass(frozen=True)
class AlbumSearchResult:
    query: str
    album_id: str
    title: str | None = None


class JmAlbumDownloader:
    def __init__(self, config: Config) -> None:
        self._config = config
        self._semaphore = asyncio.Semaphore(config.jm_download_concurrency)
        self._locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def get_album_pdf(self, album_id: str) -> AlbumPackage:
        async with self._locks[album_id]:
            cached = await asyncio.to_thread(self._cached_package, album_id)
            if cached is not None:
                return cached

            async with self._semaphore:
                if self._legacy_zip_path(album_id).exists():
                    return await asyncio.to_thread(self._convert_legacy_zip_to_pdf, album_id)
                return await asyncio.to_thread(self._download_and_pdf, album_id)

    async def search_first_album(self, query: str) -> AlbumSearchResult:
        normalized_query = query.strip()
        if not normalized_query:
            raise ValueError("search query is empty")
        return await asyncio.to_thread(self._search_first_album, normalized_query)

    def _cached_package(self, album_id: str) -> AlbumPackage | None:
        pdf_path = self._pdf_path(album_id)
        if pdf_path.exists() and pdf_path.stat().st_size > 0:
            self._ensure_pdf_encrypted(pdf_path)
            metadata = self._read_metadata(album_id)
            title = _metadata_str(metadata, "title")
            return AlbumPackage(
                album_id=album_id,
                path=pdf_path,
                upload_name=_metadata_str(metadata, "upload_name") or f"JM{album_id}.pdf",
                title=title,
            )
        return None

    async def make_upload_retry_package(self, package: AlbumPackage) -> AlbumPackage:
        return await asyncio.to_thread(self._make_upload_retry_package, package)

    def cleanup_upload_package(self, package: AlbumPackage) -> None:
        retry_dir = self._upload_retry_dir().resolve()
        path = package.path.resolve()
        if path.parent != retry_dir:
            return
        path.unlink(missing_ok=True)

    def _download_and_pdf(self, album_id: str) -> AlbumPackage:
        import jmcomic

        download_dir = self._download_dir(album_id)
        pdf_path = self._pdf_path(album_id)
        temp_pdf_path = pdf_path.with_suffix(".pdf.tmp")

        if download_dir.exists():
            shutil.rmtree(download_dir)
        download_dir.mkdir(parents=True, exist_ok=True)
        pdf_path.parent.mkdir(parents=True, exist_ok=True)
        temp_pdf_path.unlink(missing_ok=True)

        option_file = self._write_option_file(album_id, download_dir)
        logger.info("downloading JM%s into %s", album_id, download_dir)

        try:
            album, _downloader = jmcomic.download_album(
                album_id,
                jmcomic.create_option_by_file(str(option_file)),
                check_exception=True,
            )
        finally:
            option_file.unlink(missing_ok=True)

        title = self._album_title(album)
        image_paths = self._image_paths(download_dir)
        self._write_pdf(image_paths, temp_pdf_path)
        self._encrypt_pdf_in_place(temp_pdf_path)
        temp_pdf_path.replace(pdf_path)

        if self._config.delete_images_after_zip:
            shutil.rmtree(download_dir, ignore_errors=True)

        upload_name = self._upload_name(album_id, title)
        self._write_metadata(album_id, title=title, upload_name=upload_name)
        logger.info("created %s", pdf_path)
        return AlbumPackage(album_id=album_id, path=pdf_path, upload_name=upload_name, title=title)

    def _search_first_album(self, query: str) -> AlbumSearchResult:
        import jmcomic

        option_file = self._write_option_file(f"search-{uuid.uuid4().hex}", self._config.jm_work_dir / "search")
        logger.info("searching JM albums query=%r", query)

        try:
            option = jmcomic.create_option_by_file(str(option_file))
            client = option.build_jm_client()
            page = client.search_site(query, page=1)
        finally:
            option_file.unlink(missing_ok=True)

        item = next(page.iter_id_title(), None)
        if item is None:
            raise RuntimeError(f"No JM search results for: {query}")

        album_id, title = item
        result = AlbumSearchResult(query=query, album_id=str(album_id), title=str(title) if title else None)
        logger.info("JM search query=%r matched JM%s title=%r", query, result.album_id, result.title)
        return result

    def _convert_legacy_zip_to_pdf(self, album_id: str) -> AlbumPackage:
        zip_path = self._legacy_zip_path(album_id)
        pdf_path = self._pdf_path(album_id)
        temp_pdf_path = pdf_path.with_suffix(".pdf.tmp")
        extract_dir = self._config.jm_work_dir / f"legacy-zip-{album_id}-{uuid.uuid4().hex}"

        temp_pdf_path.unlink(missing_ok=True)
        if extract_dir.exists():
            shutil.rmtree(extract_dir)
        extract_dir.mkdir(parents=True, exist_ok=True)

        try:
            image_paths = self._extract_zip_images(zip_path, extract_dir)
            self._write_pdf(image_paths, temp_pdf_path)
            self._encrypt_pdf_in_place(temp_pdf_path)
            temp_pdf_path.replace(pdf_path)
        finally:
            shutil.rmtree(extract_dir, ignore_errors=True)
            temp_pdf_path.unlink(missing_ok=True)

        upload_name = f"JM{album_id}.pdf"
        self._write_metadata(album_id, title=None, upload_name=upload_name)
        logger.info("created %s from legacy zip %s", pdf_path, zip_path)
        return AlbumPackage(album_id=album_id, path=pdf_path, upload_name=upload_name)

    def _make_upload_retry_package(self, package: AlbumPackage) -> AlbumPackage:
        retry_dir = self._upload_retry_dir()
        retry_dir.mkdir(parents=True, exist_ok=True)
        self._cleanup_old_retry_files(retry_dir)

        timestamp = time.strftime("%Y%m%d%H%M%S")
        random_suffix = uuid.uuid4().hex[:8]
        suffix = package.path.suffix or ".bin"
        temp_path = retry_dir / f"JM{package.album_id}-{timestamp}-{random_suffix}{suffix}"
        shutil.copy2(package.path, temp_path)
        self._mutate_retry_file(temp_path, package.album_id)

        upload_name = self._retry_upload_name(package.upload_name, timestamp)
        return AlbumPackage(
            album_id=package.album_id,
            path=temp_path,
            upload_name=upload_name,
            title=package.title,
        )

    def _write_option_file(self, album_id: str, download_dir: Path) -> Path:
        option_file = self._config.jm_work_dir / f"jm-option-{album_id}-{uuid.uuid4().hex}.yml"
        meta_data: dict[str, Any] = {}
        if self._config.jm_proxy is not None:
            meta_data["proxies"] = self._config.jm_proxy
        if self._config.jm_avs_cookie is not None:
            meta_data["cookies"] = {"AVS": self._config.jm_avs_cookie}

        option: dict[str, Any] = {
            "log": True,
            "client": {
                "impl": self._config.jm_client_impl,
                "retry_times": 5,
            },
            "download": {
                "cache": True,
                "image": {
                    "decode": True,
                    "suffix": ".jpg",
                },
                "threading": {
                    "image": self._config.jm_image_threads,
                    "photo": self._config.jm_photo_threads,
                },
            },
            "dir_rule": {
                "base_dir": str(download_dir),
                "rule": "Bd / Pindex",
            },
        }
        if meta_data:
            option["client"]["postman"] = {"meta_data": meta_data}

        option_file.parent.mkdir(parents=True, exist_ok=True)
        option_file.write_text(yaml.safe_dump(option, allow_unicode=True, sort_keys=False), encoding="utf-8")
        return option_file

    def _image_paths(self, source_dir: Path) -> list[Path]:
        files = sorted(
            (
                path
                for path in source_dir.rglob("*")
                if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
            ),
            key=lambda path: _natural_path_key(path.relative_to(source_dir)),
        )
        if not files:
            raise RuntimeError("下载完成但没有找到图片文件")
        return files

    def _extract_zip_images(self, zip_path: Path, extract_dir: Path) -> list[Path]:
        image_paths: list[Path] = []
        with zipfile.ZipFile(zip_path) as archive:
            infos = sorted(
                (
                    info
                    for info in archive.infolist()
                    if not info.is_dir() and Path(info.filename).suffix.lower() in IMAGE_SUFFIXES
                ),
                key=lambda info: _natural_path_key(Path(info.filename)),
            )
            for index, info in enumerate(infos, start=1):
                suffix = Path(info.filename).suffix.lower() or ".jpg"
                target = extract_dir / f"{index:06d}{suffix}"
                with archive.open(info) as source, target.open("wb") as dest:
                    shutil.copyfileobj(source, dest)
                image_paths.append(target)

        if not image_paths:
            raise RuntimeError("旧 zip 缓存中没有找到图片文件")
        return image_paths

    @staticmethod
    def _write_pdf(image_paths: list[Path], pdf_path: Path) -> None:
        try:
            import img2pdf

            pdf_path.write_bytes(img2pdf.convert([str(path) for path in image_paths]))
        except Exception:  # noqa: BLE001
            logger.warning("img2pdf failed, falling back to Pillow PDF writer", exc_info=True)
            JmAlbumDownloader._write_pdf_with_pillow(image_paths, pdf_path)

    @staticmethod
    def _write_pdf_with_pillow(image_paths: list[Path], pdf_path: Path) -> None:
        from PIL import Image

        pages: list[Image.Image] = []
        try:
            for path in image_paths:
                with Image.open(path) as image:
                    pages.append(image.convert("RGB"))

            if not pages:
                raise RuntimeError("没有可写入 PDF 的图片")
            first, rest = pages[0], pages[1:]
            first.save(pdf_path, "PDF", save_all=True, append_images=rest)
        finally:
            for page in pages:
                page.close()

    def _ensure_pdf_encrypted(self, pdf_path: Path) -> None:
        if self._pdf_requires_password(pdf_path):
            return
        self._encrypt_pdf_in_place(pdf_path)
        logger.info("encrypted cached PDF %s", pdf_path)

    def _pdf_requires_password(self, pdf_path: Path) -> bool:
        import pikepdf

        try:
            with pikepdf.Pdf.open(pdf_path):
                return False
        except pikepdf.PasswordError:
            try:
                with pikepdf.Pdf.open(pdf_path, password=self._config.jm_pdf_password):
                    return True
            except pikepdf.PasswordError as exc:
                raise RuntimeError(f"{pdf_path.name} 已加密，但密码不是当前配置的 JM_PDF_PASSWORD") from exc

    def _encrypt_pdf_in_place(self, pdf_path: Path) -> None:
        encrypted_path = pdf_path.with_name(f"{pdf_path.name}.{uuid.uuid4().hex}.encrypted.tmp")
        try:
            self._write_encrypted_pdf(pdf_path, encrypted_path)
            encrypted_path.replace(pdf_path)
        finally:
            encrypted_path.unlink(missing_ok=True)

    def _write_encrypted_pdf(self, source_path: Path, target_path: Path) -> None:
        import pikepdf

        with pikepdf.Pdf.open(source_path) as pdf:
            pdf.save(
                target_path,
                encryption=pikepdf.Encryption(
                    user=self._config.jm_pdf_password,
                    owner=self._config.jm_pdf_password,
                    R=6,
                ),
            )

    @staticmethod
    def _album_title(album: Any) -> str | None:
        for attr in ("title", "name"):
            value = getattr(album, attr, None)
            if value:
                return str(value)
        return None

    @staticmethod
    def _upload_name(album_id: str, title: str | None) -> str:
        if not title:
            return f"JM{album_id}.pdf"
        return sanitize_filename(f"JM{album_id}-{title}.pdf", max_length=120)

    @staticmethod
    def _retry_upload_name(upload_name: str, timestamp: str) -> str:
        suffix = Path(upload_name).suffix or ".pdf"
        stem = upload_name[: -len(suffix)] if upload_name.endswith(suffix) else upload_name
        return sanitize_filename(f"{stem}-{timestamp}{suffix}", max_length=120)

    @staticmethod
    def _mutate_retry_file(path: Path, album_id: str) -> None:
        marker = f"\n% jmrobot upload retry {album_id} {time.time_ns()}\n".encode("ascii")
        if path.suffix.lower() == ".zip":
            with zipfile.ZipFile(path, "a", allowZip64=True) as archive:
                archive.comment = marker.strip()
            return

        with path.open("ab") as file:
            file.write(marker)

    def _read_metadata(self, album_id: str) -> dict[str, Any]:
        metadata_path = self._metadata_path(album_id)
        if not metadata_path.exists():
            return {}

        try:
            data = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            logger.warning("failed to read metadata %s", metadata_path, exc_info=True)
            return {}
        if not isinstance(data, dict):
            return {}
        return data

    def _write_metadata(self, album_id: str, title: str | None, upload_name: str) -> None:
        metadata_path = self._metadata_path(album_id)
        data = {
            "album_id": album_id,
            "title": title,
            "upload_name": upload_name,
        }
        metadata_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    @staticmethod
    def _cleanup_old_retry_files(retry_dir: Path) -> None:
        now = time.time()
        for file_path in retry_dir.glob("*"):
            if not file_path.is_file():
                continue
            try:
                if now - file_path.stat().st_mtime > 3600:
                    file_path.unlink()
            except OSError:
                logger.warning("failed to clean retry upload file %s", file_path, exc_info=True)

    def _download_dir(self, album_id: str) -> Path:
        return self._config.jm_download_dir / f"JM{album_id}"

    def _pdf_path(self, album_id: str) -> Path:
        return self._config.jm_zip_dir / f"JM{album_id}.pdf"

    def _legacy_zip_path(self, album_id: str) -> Path:
        return self._config.jm_zip_dir / f"JM{album_id}.zip"

    def _metadata_path(self, album_id: str) -> Path:
        return self._config.jm_zip_dir / f"JM{album_id}.json"

    def _upload_retry_dir(self) -> Path:
        return self._config.jm_zip_dir / "_upload_retry"


def _metadata_str(metadata: dict[str, Any], key: str) -> str | None:
    value = metadata.get(key)
    if isinstance(value, str) and value:
        return value
    return None


def _natural_path_key(path: Path) -> tuple[tuple[tuple[int, int | str], ...], ...]:
    return tuple(_natural_text_key(part) for part in path.parts)


def _natural_text_key(text: str) -> tuple[tuple[int, int | str], ...]:
    chunks: list[tuple[int, int | str]] = []
    for chunk in re.split(r"(\d+)", text):
        if not chunk:
            continue
        if chunk.isdigit():
            chunks.append((0, int(chunk)))
        else:
            chunks.append((1, chunk.lower()))
    return tuple(chunks)
