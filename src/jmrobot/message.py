from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


JM_ID_RE = re.compile(r"^[0-9]{1,12}$")
JM_COMMAND_RE = re.compile(r"^/?jm(?:\s+|(?=[0-9]))(?P<argument>.+?)\s*$", re.IGNORECASE)


@dataclass(frozen=True)
class JmCommand:
    album_id: str | None = None
    search_query: str | None = None

    @property
    def is_search(self) -> bool:
        return self.search_query is not None


def parse_jm_command(
    message: Any,
    raw_message: str,
    self_id: str,
    bot_aliases: tuple[str, ...] = (),
) -> str | None:
    command = parse_jm_request(message, raw_message, self_id, bot_aliases)
    if command is None:
        return None
    return command.album_id


def parse_jm_request(
    message: Any,
    raw_message: str,
    self_id: str,
    bot_aliases: tuple[str, ...] = (),
) -> JmCommand | None:
    text = _plain_text_without_mentions(message, raw_message, self_id).strip()
    if _mentions_self(message, raw_message, self_id):
        return _parse_command(text)

    text = _strip_alias_mention(text, bot_aliases)
    if text is None:
        return None
    return _parse_command(text.strip())


def contains_jm_command(message: Any, raw_message: str) -> bool:
    text = _plain_text_without_mentions(message, raw_message, "").strip()
    return "/jm" in text.lower() or re.search(r"\bjm(?:\s+|[0-9])", text, re.IGNORECASE) is not None


def _parse_command(text: str) -> JmCommand | None:
    match = JM_COMMAND_RE.search(text)
    if match is None:
        return None

    argument = match.group("argument").strip()
    if not argument:
        return None

    if JM_ID_RE.fullmatch(argument):
        return JmCommand(album_id=argument)

    return JmCommand(search_query=argument)


def cq_at(user_id: int) -> str:
    return f"[CQ:at,qq={user_id}]"


def _mentions_self(message: Any, raw_message: str, self_id: str) -> bool:
    if isinstance(message, list):
        for segment in message:
            if not isinstance(segment, dict):
                continue
            if segment.get("type") != "at":
                continue
            qq = str(segment.get("data", {}).get("qq", ""))
            if qq == self_id:
                return True

    return bool(self_id and re.search(rf"\[CQ:at,qq={re.escape(self_id)}(?:,|\])", raw_message))


def _plain_text_without_mentions(message: Any, raw_message: str, self_id: str) -> str:
    if isinstance(message, list):
        parts: list[str] = []
        for segment in message:
            if not isinstance(segment, dict):
                continue
            if segment.get("type") == "text":
                parts.append(str(segment.get("data", {}).get("text", "")))
        return "".join(parts)

    without_self_at = re.sub(rf"\[CQ:at,qq={re.escape(self_id)}[^\]]*\]", "", raw_message)
    without_cq = re.sub(r"\[CQ:[^\]]+\]", "", without_self_at)
    return _cq_unescape(without_cq)


def _strip_alias_mention(text: str, bot_aliases: tuple[str, ...]) -> str | None:
    if not bot_aliases:
        return None

    stripped = text.lstrip()
    for alias in bot_aliases:
        pattern = re.compile(rf"^[＠@]\s*{re.escape(alias)}(?:\s+|$)", re.IGNORECASE)
        match = pattern.match(stripped)
        if match is not None:
            return stripped[match.end() :]
    return None


def _cq_unescape(text: str) -> str:
    return (
        text.replace("&#91;", "[")
        .replace("&#93;", "]")
        .replace("&#44;", ",")
        .replace("&amp;", "&")
    )
