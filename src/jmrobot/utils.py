from __future__ import annotations

import re


ILLEGAL_FILENAME_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')


def sanitize_filename(value: str, max_length: int = 120) -> str:
    cleaned = ILLEGAL_FILENAME_RE.sub("_", value).strip(" ._")
    if not cleaned:
        cleaned = "file"
    if len(cleaned) <= max_length:
        return cleaned

    if "." not in cleaned:
        return cleaned[:max_length]

    stem, suffix = cleaned.rsplit(".", 1)
    suffix = f".{suffix}"
    return f"{stem[: max_length - len(suffix)]}{suffix}"
