"""Read the authenticated account's reaction to one message, without its text."""

from typing import Annotated

from mcp.server.fastmcp.exceptions import ToolError
from pydantic import Field
from telethon.tl.types import ReactionCustomEmoji, ReactionEmoji


def register_reaction_reads(mcp, ctx, safe_call):
    @mcp.tool(annotations={"readOnlyHint": True, "destructiveHint": False})
    async def tg_get_message_reactions(
        group: str, message_id: Annotated[int, Field(strict=True, gt=0)],
    ) -> dict:
        """Read own reaction metadata; absence does not disprove a historical effect."""
        if not group.strip() or type(message_id) is not int or message_id <= 0:
            raise ToolError("invalid_reaction_target")
        manager = await ctx.get_manager()
        entity = await manager._resolve_read_entity(group, allow_users=True)
        if entity is None:
            raise ToolError("reaction_target_unavailable")
        message = await safe_call(
            ctx.client.get_messages, entity, ids=message_id, operation_type="api",
        )
        if not message or getattr(message, "id", None) != message_id:
            raise ToolError("reaction_message_unavailable")
        own, custom = [], []
        reactions = getattr(message, "reactions", None)
        for item in (reactions.results if reactions else []):
            if item.chosen_order is None:
                continue
            if isinstance(item.reaction, ReactionEmoji):
                own.append(item.reaction.emoticon)
            elif isinstance(item.reaction, ReactionCustomEmoji):
                custom.append(item.reaction.document_id)
            else:
                raise ToolError("reaction_type_unavailable")
        return {"message_id": message_id, "own_reactions": own,
                "own_custom_emoji_ids": custom, "observed": True}
