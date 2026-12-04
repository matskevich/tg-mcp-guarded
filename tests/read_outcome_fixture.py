"""Synthetic stdio provider for testing the actual registered MCP tool, no auth."""

import asyncio
import sys
from datetime import datetime, timezone
from types import SimpleNamespace

from telethon import errors
from telethon.tl.types import Message, PeerUser, User

import mcp_server_read as server
from tganalytics.domain.groups import GroupManager

scenario = sys.argv[1]
marker = "do-not-export-body-session-secret"


async def entity(identifier):
    if scenario == "resolve_error":
        raise RuntimeError(marker)
    if scenario == "not_found":
        raise errors.UsernameNotOccupiedError(None)
    if scenario == "wrong_peer":
        raise errors.PeerIdInvalidError(None)
    return User(id=42)


async def iterate(entity, **kwargs):
    if scenario == "timeout":
        raise asyncio.TimeoutError(marker)
    if scenario == "history_error":
        raise RuntimeError(marker)
    if scenario == "denied":
        raise PermissionError(marker)
    if scenario == "ok":
        yield Message(
            id=7,
            peer_id=PeerUser(42),
            from_id=PeerUser(42),
            message="synthetic",
            date=datetime.now(timezone.utc),
        )


async def manager():
    if scenario == "manager_error":
        raise RuntimeError(marker)
    return GroupManager(SimpleNamespace(get_entity=entity, iter_messages=iterate))


server.ctx.get_manager = manager
server.mcp.run()
