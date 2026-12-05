"""Hermetic MCP reads: no Telegram session, credentials, or transport."""
import json
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

from mcp.server.fastmcp import FastMCP
from telethon.tl.types import ReactionCustomEmoji, ReactionEmoji

from mcp_read_reactions import register_reaction_reads


class OwnReactions(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.message = SimpleNamespace(id=1128, text="must not be returned", reactions=None)
        self.client = SimpleNamespace(get_messages=AsyncMock(return_value=self.message))
        self.manager = SimpleNamespace(_resolve_read_entity=AsyncMock(return_value="exact-entity"))
        self.ctx = SimpleNamespace(client=self.client, get_manager=AsyncMock(return_value=self.manager))
        self.calls = []

        async def safe_call(function, *args, **kwargs):
            self.calls.append(kwargs.pop("operation_type"))
            return await function(*args, **kwargs)

        self.server = FastMCP("fixture")
        register_reaction_reads(self.server, self.ctx, safe_call)

    async def call(self, **args):
        result = await self.server.call_tool("tg_get_message_reactions", args)
        # The installed MCP release returns content blocks; newer releases may
        # additionally return structured content. Exercise the installed ABI.
        if isinstance(result, tuple):
            return result[1]
        return json.loads(result[0].text)

    async def test_only_own_standard_and_custom_without_body(self):
        self.message.reactions = SimpleNamespace(results=[
            SimpleNamespace(chosen_order=0, reaction=ReactionEmoji("👾")),
            SimpleNamespace(chosen_order=None, reaction=ReactionEmoji("👍")),
            SimpleNamespace(chosen_order=1, reaction=ReactionCustomEmoji(42)),
        ])
        result = await self.call(group="-100123", message_id=1128)
        self.assertEqual(result, {"message_id": 1128, "own_reactions": ["👾"],
                                  "own_custom_emoji_ids": [42], "observed": True})
        self.assertEqual(self.calls, ["api"])
        self.manager._resolve_read_entity.assert_awaited_once_with("-100123", allow_users=True)
        self.client.get_messages.assert_awaited_once_with("exact-entity", ids=1128)

    async def test_no_reaction_is_observed_not_historical_failure(self):
        result = await self.call(group="-100123", message_id=1128)
        self.assertEqual(result["own_reactions"], [])
        self.assertTrue(result["observed"])

    async def test_missing_or_mismatched_message_is_error(self):
        for message in (None, SimpleNamespace(id=999)):
            self.client.get_messages.return_value = message
            with self.assertRaisesRegex(Exception, "reaction_message_unavailable"):
                await self.call(group="-100123", message_id=1128)

    async def test_unresolved_target_never_falls_back_to_unscoped_read(self):
        self.manager._resolve_read_entity.return_value = None
        with self.assertRaisesRegex(Exception, "reaction_target_unavailable"):
            await self.call(group="-100123", message_id=1128)
        self.client.get_messages.assert_not_awaited()

    async def test_strict_ids_fail_before_provider(self):
        for value in (True, "1128", 1128.0, 0, -1):
            with self.assertRaises(Exception):
                await self.call(group="-100123", message_id=value)
        self.ctx.get_manager.assert_not_awaited()

    async def test_provider_failure_remains_unknown(self):
        self.client.get_messages.side_effect = TimeoutError("fixture-read-timeout")
        with self.assertRaisesRegex(Exception, "fixture-read-timeout"):
            await self.call(group="-100123", message_id=1128)

    async def test_unknown_own_reaction_is_not_empty_success(self):
        self.message.reactions = SimpleNamespace(results=[
            SimpleNamespace(chosen_order=0, reaction=object()),
        ])
        with self.assertRaisesRegex(Exception, "reaction_type_unavailable"):
            await self.call(group="-100123", message_id=1128)

    async def test_catalog_has_exact_read_only_schema(self):
        tools = await self.server.list_tools()
        self.assertEqual([t.name for t in tools], ["tg_get_message_reactions"])
        tool = tools[0]
        self.assertTrue(tool.annotations.readOnlyHint)
        self.assertFalse(tool.annotations.destructiveHint)
        self.assertEqual(tool.inputSchema["properties"]["message_id"]["type"], "integer")


if __name__ == "__main__":
    unittest.main()
