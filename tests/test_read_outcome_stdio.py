"""Actual stdio response/schema acceptance, with exclusively synthetic provider IO."""

import json
import os
import sys
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


@pytest.mark.parametrize(
    "scenario,status,reason",
    [
        ("ok", "ok", "messages_returned"),
        ("empty", "empty", "no_matching_messages"),
        ("resolve_error", "unavailable", "provider_error"),
        ("history_error", "unavailable", "provider_error"),
        ("manager_error", "unavailable", "provider_error"),
        ("wrong_peer", "unavailable", "invalid_peer"),
        ("not_found", "not_found", "username_not_found"),
        ("timeout", "unavailable", "timeout"),
        ("denied", "denied", "permission_denied"),
    ],
)
@pytest.mark.asyncio
async def test_native_stdio_outcome(scenario, status, reason, tmp_path):
    root = Path(__file__).resolve().parents[1]
    env = {
        "PATH": os.defpath,
        "HOME": str(tmp_path),
        "TG_ENV_FILE": "/dev/null",
        "TG_API_ID": "1",
        "TG_API_HASH": "synthetic",
        "TG_DATA_DIR": str(tmp_path / "data"),
        "TG_DISABLE_RATE_LIMIT_FOR_TESTS": "1",
        "PYTEST_CURRENT_TEST": "isolated-read",
        "PYTHONPATH": str(root / "tganalytics") + os.pathsep + str(root),
    }
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(root / "tests/read_outcome_fixture.py"), scenario],
        env=env,
        cwd=str(tmp_path),
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            schema = next(t.inputSchema for t in tools if t.name == "tg_get_messages")
            assert set(schema["properties"]) == {
                "group",
                "limit",
                "min_id",
                "max_id",
                "offset_id",
            }
            result = await session.call_tool(
                "tg_get_messages",
                {
                    "group": "42",
                    "limit": 3,
                    "min_id": 6,
                    "max_id": 9,
                },
            )
            text = "\n".join(c.text for c in result.content if c.type == "text")
            assert "do-not-export" not in text
            payload = json.loads(text[text.index("{") :])
            assert payload["read_outcome"]["status"] == status
            assert payload["read_outcome"]["reason"] == reason
            assert bool(result.isError) is (status not in {"ok", "empty"})
            if not result.isError:
                assert payload["count"] == len(payload["messages"])
            else:
                assert "count" not in payload and "messages" not in payload
