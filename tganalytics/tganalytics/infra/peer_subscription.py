"""Bounded read-only entity bootstrap inside the receiver's guarded client."""

import asyncio
import re


class PeerSubscriptionError(ValueError):
    def __init__(self, reason_code, phase="entity_resolution"):
        reasons = {
            "invalid_argument",
            "peer_unresolved",
            "peer_identity_mismatch",
            "entity_resolution_timeout",
            "entity_resolution_failed",
            "waiter_capacity",
            "subscription_unavailable",
            "subscription_timeout",
            "peer_subscription_failed",
        }
        phases = {
            "entity_resolution",
            "request_validation",
            "admission",
            "subscription",
        }
        self.reason_code = (
            reason_code if reason_code in reasons else "peer_subscription_failed"
        )
        self.phase = phase if phase in phases else "subscription"
        super().__init__("peer_subscription_failed")


def username_hint(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"@?[A-Za-z][A-Za-z0-9_]{4,31}", value
    ):
        raise PeerSubscriptionError("invalid_argument", "request_validation")
    return value.lstrip("@")


async def resolve_peer(client, peer, safe_call, hint=None, *, timeout_seconds=5):
    if type(peer) is not int or peer == 0:
        raise PeerSubscriptionError("invalid_argument", "request_validation")
    if hint is not None:
        hint = username_hint(hint)
    from telethon.utils import get_peer_id

    try:
        async with asyncio.timeout(timeout_seconds):
            try:
                entity = await safe_call(
                    client.get_input_entity, peer, operation_type="api"
                )
            except ValueError:
                if hint is None:
                    raise PeerSubscriptionError("peer_unresolved") from None
                entity = await safe_call(
                    client.get_input_entity, hint, operation_type="api"
                )
            if get_peer_id(entity) != peer:
                raise PeerSubscriptionError("peer_identity_mismatch")
            return entity
    except PeerSubscriptionError:
        raise
    except asyncio.TimeoutError:
        raise PeerSubscriptionError("entity_resolution_timeout") from None
    except Exception:
        raise PeerSubscriptionError("entity_resolution_failed") from None
