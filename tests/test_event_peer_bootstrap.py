import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from telethon.tl.types import InputPeerUser

from tganalytics.infra.event_socket import EventSocket
from tganalytics.infra.event_spool import EventSpool
from tganalytics.infra.peer_subscription import PeerSubscriptionError, resolve_peer


async def safe(fn, *args, **kwargs):
    assert kwargs.pop("operation_type") == "api"
    return await fn(*args, **kwargs)


@pytest.mark.asyncio
async def test_numeric_known_peer_keeps_one_resolution_and_guard():
    client = SimpleNamespace(
        get_input_entity=AsyncMock(return_value=InputPeerUser(20, 123))
    )
    assert (await resolve_peer(client, 20, safe)).user_id == 20
    client.get_input_entity.assert_awaited_once_with(20)


@pytest.mark.asyncio
async def test_username_fallback_requires_the_same_marked_numeric_identity():
    client = SimpleNamespace(
        get_input_entity=AsyncMock(
            side_effect=[ValueError("not cached"), InputPeerUser(20, 123)]
        )
    )
    assert (await resolve_peer(client, 20, safe, "@known_peer")).user_id == 20
    assert [c.args for c in client.get_input_entity.await_args_list] == [
        (20,),
        ("known_peer",),
    ]
    client.get_input_entity = AsyncMock(
        side_effect=[ValueError("not cached"), InputPeerUser(21, 999)]
    )
    with pytest.raises(PeerSubscriptionError) as error:
        await resolve_peer(client, 20, safe, "known_peer")
    assert error.value.reason_code == "peer_identity_mismatch"
    assert "999" not in str(error.value)


@pytest.mark.asyncio
async def test_no_hint_and_network_failure_do_not_try_other_entities():
    client = SimpleNamespace(
        get_input_entity=AsyncMock(side_effect=ValueError("private entity error"))
    )
    with pytest.raises(PeerSubscriptionError) as error:
        await resolve_peer(client, 20, safe)
    assert error.value.reason_code == "peer_unresolved"
    client.get_input_entity.assert_awaited_once_with(20)
    client.get_input_entity = AsyncMock(side_effect=OSError("private transport error"))
    with pytest.raises(PeerSubscriptionError) as error:
        await resolve_peer(client, 20, safe, "known_peer")
    assert error.value.reason_code == "entity_resolution_failed"
    assert client.get_input_entity.await_count == 1


@pytest.mark.asyncio
async def test_resolution_timeout_is_bounded_and_sanitized():
    async def blocked(*_):
        await asyncio.sleep(10)

    client = SimpleNamespace(get_input_entity=blocked)
    with pytest.raises(PeerSubscriptionError) as error:
        await resolve_peer(client, 20, safe, "known_peer", timeout_seconds=0.01)
    assert error.value.reason_code == "entity_resolution_timeout"


@pytest.mark.parametrize(
    "hint", ["", "https://t.me/known_peer", "x", 123, True, "name with space"]
)
@pytest.mark.asyncio
async def test_invalid_hint_fails_without_provider_read(hint):
    client = SimpleNamespace(get_input_entity=AsyncMock())
    with pytest.raises(PeerSubscriptionError) as error:
        await resolve_peer(client, 20, safe, hint)
    assert error.value.reason_code == "invalid_argument"
    client.get_input_entity.assert_not_awaited()


async def request(path, value):
    reader, writer = await asyncio.open_unix_connection(str(path))
    writer.write(json.dumps(value).encode() + b"\n")
    await writer.drain()
    result = json.loads(await reader.readline())
    writer.close()
    await writer.wait_closed()
    return result


@pytest.mark.asyncio
async def test_hinted_socket_repeat_restart_and_mismatch_preserve_spool(tmp_path):
    path, socket_path = tmp_path / "spool.sqlite", tmp_path / "events.sock"
    spool = EventSpool(path, 1, {10})
    spool.seed(10, 7)
    stream = spool.stream_id
    calls = []
    client = SimpleNamespace(
        get_input_entity=AsyncMock(
            side_effect=[ValueError("missing"), InputPeerUser(20, 123)]
        )
    )

    async def subscribe(peer, username_hint=None):
        if peer in spool.peers:
            return
        calls.append(peer)
        await resolve_peer(client, peer, safe, username_hint)
        spool.add_peer(peer, 50)

    service = EventSocket(spool, subscribe=subscribe, subscribe_hint=subscribe)
    service.ready = True
    server = await service.start(socket_path)
    try:
        result = await request(
            socket_path, {"add_peer": 20, "username_hint": "known_peer"}
        )
        assert result["peer_ids"] == [10, 20] and result["username_bootstrap"]
        await request(socket_path, {"add_peer": 20, "username_hint": "known_peer"})
        assert calls == [20]
        client.get_input_entity = AsyncMock(
            side_effect=[ValueError("missing"), InputPeerUser(21, 456)]
        )
        result = await request(
            socket_path, {"add_peer": 30, "username_hint": "other_peer"}
        )
        assert result == {
            "error": "invalid_event_request",
            "reason_code": "peer_identity_mismatch",
            "phase": "entity_resolution",
        }
        assert 30 not in spool.peers and spool.checkpoint(30) is None
        result = await request(
            socket_path, {"add_peer": 40, "username_hint": "other_peer", "limit": True}
        )
        assert result["reason_code"] == "invalid_argument" and calls == [20, 30]
    finally:
        server.close()
        await server.wait_closed()
        spool.close()
    spool = EventSpool(path, 1, {10}, restore_peers=True)
    assert spool.stream_id == stream and spool.peers == {10, 20}
    assert spool.checkpoint(10) == 7 and spool.checkpoint(20) == 50
    spool.close()


@pytest.mark.asyncio
async def test_waiter_capacity_and_subscriber_error_are_not_generic_or_private(
    tmp_path,
):
    spool = EventSpool(tmp_path / "spool.sqlite", 1, {10})

    async def fail(_):
        raise ValueError("PRIVATE_SECRET_TEXT")

    service = EventSocket(spool, subscribe=fail)
    service.ready = True
    server = await service.start(tmp_path / "events.sock")
    try:
        service.waiters = 32
        result = await request(tmp_path / "events.sock", {})
        assert result["reason_code"] == "waiter_capacity" and service.waiters == 32
        service.waiters = 0
        result = await request(tmp_path / "events.sock", {"add_peer": 20})
        assert result["reason_code"] == "peer_subscription_failed"
        assert "PRIVATE" not in json.dumps(result) and service.waiters == 0
    finally:
        server.close()
        await server.wait_closed()
        spool.close()


def load_receiver():
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location(
        "bootstrap_receiver",
        Path(__file__).parents[1] / "scripts/telegram_event_receiver.py",
    )
    receiver = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(receiver)
    return receiver


@pytest.mark.asyncio
async def test_real_subscription_seeds_only_matched_peer_and_reuses_binding(tmp_path):
    receiver = load_receiver()
    spool = EventSpool(tmp_path / "spool.sqlite", 1, {10})
    client = SimpleNamespace(
        get_input_entity=AsyncMock(
            side_effect=[ValueError("missing"), InputPeerUser(20, 123)]
        ),
        get_messages=AsyncMock(return_value=[]),
    )
    fatal = asyncio.Event()
    await receiver.subscribe_peer(
        client, spool, 20, safe, fatal, username_hint="known_peer"
    )
    assert spool.checkpoint(20) == 0 and not fatal.is_set()
    await receiver.subscribe_peer(
        client, spool, 20, safe, fatal, username_hint="known_peer"
    )
    assert client.get_input_entity.await_count == 2
    spool.close()


@pytest.mark.asyncio
async def test_cancelled_catchup_after_binding_requires_reconciliation(
    tmp_path, monkeypatch
):
    receiver = load_receiver()
    spool = EventSpool(tmp_path / "spool.sqlite", 1, {10})
    client = SimpleNamespace(
        get_input_entity=AsyncMock(return_value=InputPeerUser(20, 123)),
        get_messages=AsyncMock(return_value=[]),
    )
    fatal = asyncio.Event()
    monkeypatch.setattr(
        receiver, "reconcile", AsyncMock(side_effect=asyncio.CancelledError)
    )
    with pytest.raises(asyncio.CancelledError):
        await receiver.subscribe_peer(client, spool, 20, safe, fatal)
    assert spool.checkpoint(20) == 0 and fatal.is_set()
    spool.close()


def test_read_socket_import_does_not_require_a_telegram_client():
    import subprocess
    import sys

    subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; sys.modules['telethon']=None; from tganalytics.infra.event_socket import EventSocket",
        ],
        check=True,
    )
