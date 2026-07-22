from jmrobot.message import parse_jm_command, parse_jm_request


def test_parse_jm_command_from_segment_message() -> None:
    message = [
        {"type": "at", "data": {"qq": "12345"}},
        {"type": "text", "data": {"text": " /jm 438696"}},
    ]

    assert parse_jm_command(message, "", "12345") == "438696"


def test_parse_jm_command_from_cq_message() -> None:
    raw_message = "[CQ:at,qq=12345] /jm438696"

    assert parse_jm_command(raw_message, raw_message, "12345") == "438696"


def test_ignore_message_without_self_at() -> None:
    message = [
        {"type": "at", "data": {"qq": "67890"}},
        {"type": "text", "data": {"text": " /jm 438696"}},
    ]

    assert parse_jm_command(message, "", "12345") is None


def test_parse_jm_command_from_alias_text_mention() -> None:
    message = [{"type": "text", "data": {"text": "@conna   /jm 438691"}}]

    assert parse_jm_command(message, "", "12345", bot_aliases=("conna",)) == "438691"


def test_parse_jm_search_from_segment_message() -> None:
    message = [
        {"type": "at", "data": {"qq": "12345"}},
        {"type": "text", "data": {"text": " /jm some title"}},
    ]

    command = parse_jm_request(message, "", "12345")

    assert command is not None
    assert command.album_id is None
    assert command.search_query == "some title"


def test_parse_jm_search_from_alias_text_mention() -> None:
    message = [{"type": "text", "data": {"text": "@conna   /jm some title"}}]

    command = parse_jm_request(message, "", "12345", bot_aliases=("conna",))

    assert command is not None
    assert command.album_id is None
    assert command.search_query == "some title"
