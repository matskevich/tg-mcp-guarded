"""Small, guarded acknowledgement reactions; never replace an owner's reaction."""

import gzip
import json

from telethon.tl.functions.messages import (
    GetAvailableReactionsRequest,
    SendReactionRequest,
    SearchCustomEmojiRequest,
    GetCustomEmojiDocumentsRequest,
    GetStickerSetRequest,
)
from telethon.tl.types import ReactionEmoji, ReactionCustomEmoji, InputStickerSetShortName


async def document_is_static(ns, doc):
    if doc.mime_type in {"image/webp", "image/png", "image/jpeg"}:
        return not any(type(a).__name__ == "DocumentAttributeAnimated" for a in doc.attributes)
    if doc.mime_type != "application/x-tgsticker":
        return False
    # Static vector emoji also use TGS. Inspect animation properties, not MIME alone.
    data = await ns["safe_call"](ns["ctx"].client.download_media, doc,
        file=bytes, operation_type="api")
    if not isinstance(data, bytes) or len(data) > 256_000:
        return False
    try:
        vector = json.loads(gzip.decompress(data))
    except (ValueError, OSError):
        return False
    def moving(value):
        if isinstance(value, dict):
            if value.get("a") == 1 or "tm" in value or isinstance(value.get("x"), str):
                return True
            return any(moving(v) for v in value.values())
        return isinstance(value, list) and any(moving(v) for v in value)
    start, end = vector.get("ip", 0), vector.get("op", 1)
    layers = vector.get("layers", [])
    return bool(layers) and not moving(vector) and all(
        layer.get("ip", start) <= start and layer.get("op", end) >= end for layer in layers)


async def read_reactions(ns, group, message_id):
    manager = await ns["ctx"].get_manager()
    entity = await manager._resolve_read_entity(group, allow_users=True)
    message = await ns["safe_call"](
        ns["ctx"].client.get_messages, entity, ids=message_id, operation_type="api")
    if not message or getattr(message, "id", None) != message_id:
        raise ValueError("reaction_message_unavailable")
    reactions = getattr(message, "reactions", None)
    own = []
    custom = []
    custom_details = []
    for item in (reactions.results if reactions else []):
        if item.chosen_order is None:
            continue
        reaction = item.reaction
        if isinstance(reaction, ReactionCustomEmoji):
            custom.append(reaction.document_id)
        else:
            own.append(getattr(reaction, "emoticon", "unknown"))
    if custom:
        docs = await ns["safe_call"](ns["ctx"].client,
            GetCustomEmojiDocumentsRequest(document_id=custom), operation_type="api")
        by_id = {doc.id: doc for doc in docs}
        for document_id in custom:
            doc = by_id.get(document_id)
            custom_details.append({"id": document_id, "mime_type": getattr(doc, "mime_type", None),
                "static": bool(doc and await document_is_static(ns, doc))})
            own.append(next((getattr(a, "alt", "") for a in getattr(doc, "attributes", [])
                             if type(a).__name__ == "DocumentAttributeCustomEmoji"), "custom"))
    return {"message_id": message_id, "own_reactions": own,
            "own_custom_emoji_ids": custom, "own_custom_emoji": custom_details, "observed": True}


async def dog_document(ns):
    """Resolve a real dog emoji; no purchase, installation, or fallback symbol."""
    await ns["ctx"].get_manager()
    # Telegram's official still-emoji pack avoids an animated global-search result.
    pack = await ns["safe_call"](ns["ctx"].client,
        GetStickerSetRequest(stickerset=InputStickerSetShortName(short_name="StaticEmoji"), hash=0),
        operation_type="api")
    for doc in sorted(getattr(pack, "documents", []), key=lambda d: d.id):
        if (any(type(a).__name__ == "DocumentAttributeCustomEmoji" and a.alt == "🐶"
                for a in doc.attributes) and await document_is_static(ns, doc)):
            return doc.id
    result = await ns["safe_call"](ns["ctx"].client,
        SearchCustomEmojiRequest(emoticon="🐶", hash=0), operation_type="api")
    ids = sorted(set(getattr(result, "document_id", [])))[:300]
    if not ids:
        raise ValueError("dog_custom_emoji_unavailable")
    for offset in range(0, len(ids), 100):
        docs = await ns["safe_call"](ns["ctx"].client,
            GetCustomEmojiDocumentsRequest(document_id=ids[offset:offset + 100]), operation_type="api")
        for doc in sorted(docs, key=lambda d: d.id):
            if (any(type(a).__name__ == "DocumentAttributeCustomEmoji" and a.alt == "🐶"
                    for a in doc.attributes) and await document_is_static(ns, doc)):
                return doc.id
    raise ValueError("static_dog_custom_emoji_unavailable")



def register_reads(ns):
    @ns["mcp"].tool()
    async def tg_get_message_reactions(group: str, message_id: int) -> dict:
        """Read the logged-in account's reactions to one exact message."""
        if message_id <= 0:
            return {"error": "positive message_id required"}
        return await read_reactions(ns, group, message_id)

    @ns["mcp"].tool()
    async def tg_get_available_reactions() -> dict:
        """Read active standard emoji; no custom/paid reaction purchase."""
        await ns["ctx"].get_manager()
        result = await ns["safe_call"](
            ns["ctx"].client, GetAvailableReactionsRequest(hash=0), operation_type="api")
        return {"emojis": [r.reaction for r in result.reactions if not r.inactive],
                "custom_acknowledgements": {"🐶": await dog_document(ns)}}


def register_actions(ns):
    @ns["mcp"].tool()
    async def tg_acknowledge_message(
        group: str, message_id: int, emoji: str,
        dry_run: bool = True, confirm: bool = False,
        confirmation_text: str = "", approval_code: str = "",
    ) -> dict:
        """Acknowledge one message with a standard reaction, preserving human reactions.

        All normal ActionMCP allowlist, process, approval and duplicate gates apply.
        A successful write still requires independent ReadMCP verification.
        """
        ok, error = ns["_check_action_preconditions"](
            group, dry_run=dry_run, confirm=confirm, confirmation_text=confirmation_text)
        if not ok:
            return ns["_blocked"](error or "preconditions failed")
        if message_id <= 0 or emoji not in {"🤖", "👾", "👀", "🐶"}:
            return ns["_blocked"]("invalid acknowledgement message or emoji")
        document_id = await dog_document(ns) if emoji == "🐶" else None
        action_hash = ns["_hash_payload"]({
            "action": "acknowledge_message", "target": ns["_normalize_target"](group),
            "message_id": message_id, "emoji": emoji, "custom_emoji_id": document_id})
        ok, error, meta = ns["_approval_gate"](
            action_hash=action_hash, dry_run=dry_run, approval_code=approval_code)
        if not ok:
            return ns["_blocked"](error or "approval gate blocked")
        if dry_run:
            return {"success": True, "dry_run": True, "action_hash": action_hash,
                    "target": group, "message_id": message_id, "emoji": emoji, **(meta or {})}
        duplicate, retry = ns["_check_recent_duplicate"](action_hash)
        if duplicate:
            return ns["_blocked"]("duplicate action blocked", retry_after_sec=retry)
        observed = await read_reactions(ns, group, message_id)
        # The owner may request migration from our looping dog to a still dog.
        # Preserve every other existing reaction, including mixed human choices.
        migrate_looping_dog = (emoji == "🐶" and observed["own_reactions"] == ["🐶"]
            and len(observed.get("own_custom_emoji", [])) == 1
            and observed["own_custom_emoji"][0]["static"] is False)
        if observed["own_reactions"] and not migrate_looping_dog:
            return {"success": True, "written": False, "preserved_existing": True, **observed}
        manager = await ns["ctx"].get_manager()
        entity = await manager._resolve_target_entity(group)
        # Fence before RPC: an exception may mean accepted remotely, never retry blindly.
        ns["_mark_action_executed"](action_hash)
        try:
            await ns["safe_call"](ns["ctx"].client, SendReactionRequest(
                peer=entity, msg_id=message_id, reaction=[ReactionCustomEmoji(document_id=document_id) if document_id
                          else ReactionEmoji(emoticon=emoji)],
                big=False, add_to_recent=False), operation_type="group_msg")
        except Exception:
            return {"success": False, "reconciliation_required": True,
                    "message_id": message_id, "action_hash": action_hash}
        return {"success": True, "written": True, "message_id": message_id,
                "emoji": emoji, "action_hash": action_hash}
