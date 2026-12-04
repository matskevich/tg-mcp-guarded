"""Bounded, non-secret history-read outcomes; never infer deletion from emptiness."""

import asyncio

from telethon import errors

from tganalytics.infra.limiter import CircuitBreakerOpenError
from tganalytics.infra.reply_budget import LocalQuotaExceeded


class MessageReadError(RuntimeError):
    """A failed history read, distinct from a successfully read empty interval."""

    def __init__(self, status, reason, stage):
        self.outcome = {
            "version": 1,
            "status": status,
            "reason": reason,
            "stage": stage,
            "source_read": False,
        }
        super().__init__("telegram_read_" + status)


def read_error(exc, stage):
    """Classify by type only. Exception strings and request objects stay private."""
    if isinstance(exc, MessageReadError):
        return exc
    status, reason = "unavailable", "provider_error"
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
        reason = "timeout"
    elif isinstance(exc, (errors.FloodWaitError, CircuitBreakerOpenError)):
        reason = "cooldown"
    elif isinstance(exc, LocalQuotaExceeded):
        status, reason = "denied", "policy_denied"
    elif isinstance(exc, PermissionError):
        status, reason = "denied", "permission_denied"
    elif isinstance(
        exc,
        (
            errors.ChannelPrivateError,
            errors.ChatAdminRequiredError,
            errors.UserBannedInChannelError,
        ),
    ):
        status, reason = "denied", "peer_access_denied"
    elif isinstance(exc, (errors.AuthKeyUnregisteredError, errors.SessionRevokedError)):
        reason = "account_unavailable"
    elif stage == "resolve" and isinstance(exc, errors.UsernameNotOccupiedError):
        # This is a target lookup result, never evidence that a message was deleted.
        status, reason = "not_found", "username_not_found"
    elif isinstance(exc, (errors.PeerIdInvalidError, errors.UsernameInvalidError)):
        reason = "invalid_peer"
    elif isinstance(exc, (ConnectionError, OSError)):
        reason = "transport_error"
    return MessageReadError(status, reason, stage)


def history_result(messages):
    """Keep successful legacy fields, adding an explicit versioned outcome."""
    return {
        "count": len(messages),
        "messages": messages,
        "read_outcome": {
            "version": 1,
            "status": "ok" if messages else "empty",
            "reason": "messages_returned" if messages else "no_matching_messages",
            "stage": "history",
            "source_read": True,
        },
    }
