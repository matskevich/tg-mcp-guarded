"""History failures must not become successful empty reads. No live sessions/RPC."""

import asyncio
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from telethon import errors
from telethon.tl.types import Message, PeerUser, User

from tganalytics.domain.groups import GroupManager
from tganalytics.domain.read_outcome import MessageReadError, history_result
from tganalytics.infra.limiter import CircuitBreakerOpenError

SECRET = "private-body-session-env-value"


def manager_with(rows=(), *, resolve_error=None, history_error=None):
    async def iterate(entity, **kwargs):
        for row in rows:
            yield row
        if history_error:
            raise history_error

    client = SimpleNamespace(
        get_entity=AsyncMock(return_value=User(id=42), side_effect=resolve_error),
        iter_messages=iterate,
    )
    return GroupManager(client)


def message(peer=42):
    return Message(
        id=7,
        peer_id=PeerUser(peer),
        from_id=PeerUser(peer),
        message="synthetic",
        date=datetime.now(timezone.utc),
    )


@pytest.mark.asyncio
async def test_empty_interval_is_a_success_not_message_deletion():
    records = await manager_with().get_messages("42", min_id=6, max_id=9, limit=3)
    assert history_result(records) == {
        "count": 0,
        "messages": [],
        "read_outcome": {
            "version": 1,
            "status": "empty",
            "reason": "no_matching_messages",
            "stage": "history",
            "source_read": True,
        },
    }


@pytest.mark.asyncio
async def test_service_only_interval_remains_successful_empty():
    service = SimpleNamespace(message=None, media=None, rich_message=None)
    assert (
        history_result(await manager_with([service]).get_messages("42"))[
            "read_outcome"
        ]["status"]
        == "empty"
    )


@pytest.mark.asyncio
async def test_success_preserves_legacy_list_records():
    records = await manager_with([message()]).get_messages("42")
    assert records[0]["id"] == 7
    assert history_result(records)["read_outcome"]["status"] == "ok"


@pytest.mark.parametrize("where", ["resolve", "history"])
@pytest.mark.parametrize(
    "exc,status,reason",
    [
        (RuntimeError(SECRET), "unavailable", "provider_error"),
        (asyncio.TimeoutError(SECRET), "unavailable", "timeout"),
        (ConnectionError(SECRET), "unavailable", "transport_error"),
        (PermissionError(SECRET), "denied", "permission_denied"),
        (errors.PeerIdInvalidError(None), "unavailable", "invalid_peer"),
        (errors.ChannelPrivateError(None), "denied", "peer_access_denied"),
        (errors.UsernameNotOccupiedError(None), "not_found", "username_not_found"),
        (errors.AuthKeyUnregisteredError(None), "unavailable", "account_unavailable"),
        (errors.FloodWaitError(None, capture=1), "unavailable", "cooldown"),
        (CircuitBreakerOpenError(1), "unavailable", "cooldown"),
    ],
)
@pytest.mark.asyncio
async def test_failures_are_typed_and_secret_free(where, exc, status, reason, caplog):
    manager = manager_with(**{where + "_error": exc})
    with pytest.raises(MessageReadError) as caught:
        await manager.get_messages("42")
    if where == "history" and isinstance(exc, errors.UsernameNotOccupiedError):
        status, reason = "unavailable", "provider_error"
    outcome = caught.value.outcome
    assert outcome == {
        "version": 1,
        "status": status,
        "reason": reason,
        "stage": where,
        "source_read": False,
    }
    assert SECRET not in str(caught.value) + json.dumps(outcome) + caplog.text


@pytest.mark.asyncio
async def test_partial_iterator_failure_discards_partial_success():
    with pytest.raises(MessageReadError):
        await manager_with(
            [message()], history_error=RuntimeError(SECRET)
        ).get_messages("42")


@pytest.mark.asyncio
async def test_wrong_peer_never_escapes_as_a_message():
    with pytest.raises(MessageReadError) as caught:
        await manager_with([message(99)]).get_messages("42")
    assert caught.value.outcome["reason"] == "peer_mismatch"


@pytest.mark.asyncio
async def test_unresolved_peer_is_unknown_not_deleted():
    manager = manager_with()
    manager.client.get_entity.return_value = None
    with pytest.raises(MessageReadError) as caught:
        await manager.get_messages("42")
    assert caught.value.outcome["status"] == "unavailable"
    assert caught.value.outcome["reason"] == "peer_unresolved"


@pytest.mark.asyncio
async def test_strict_title_lookup_does_not_swallow_timeout():
    manager = manager_with()

    async def dialogs(**kwargs):
        raise asyncio.TimeoutError(SECRET)
        yield  # pragma: no cover

    manager.client.iter_dialogs = dialogs
    with pytest.raises(MessageReadError) as caught:
        await manager.get_messages("synthetic title")
    assert caught.value.outcome["reason"] == "timeout"


@pytest.mark.asyncio
async def test_non_history_resolver_keeps_legacy_default():
    assert (
        await manager_with(resolve_error=ValueError(SECRET))._resolve_read_entity("42")
        is None
    )


@pytest.mark.asyncio
async def test_cancellation_is_not_converted_to_unavailable():
    with pytest.raises(asyncio.CancelledError):
        await manager_with(history_error=asyncio.CancelledError()).get_messages("42")


@pytest.mark.asyncio
async def test_mcp_registered_dispatch_raises_safe_typed_error(monkeypatch):
    import mcp_server_read as server
    from mcp.server.fastmcp.exceptions import ToolError

    monkeypatch.setattr(
        server.ctx,
        "get_manager",
        AsyncMock(return_value=manager_with(resolve_error=RuntimeError(SECRET))),
    )
    with pytest.raises(ToolError) as caught:
        await server.mcp.call_tool("tg_get_messages", {"group": "42"})
    text = str(caught.value)
    payload = json.loads(text[text.index("{") :])
    assert payload["read_outcome"]["reason"] == "provider_error"
    assert SECRET not in text
