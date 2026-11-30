"""Read-only topic listing survives the channels -> messages schema move."""
import ast
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock

import pytest


@pytest.mark.asyncio
@pytest.mark.parametrize('namespace,field', [('channels', 'channel'), ('messages', 'peer')])
async def test_topic_list_and_exact_read_use_installed_schema(monkeypatch, namespace, field):
    import sys

    channels = ModuleType('telethon.tl.functions.channels')
    messages = ModuleType('telethon.tl.functions.messages')
    module = channels if namespace == 'channels' else messages
    entity = object()
    requests = []

    def request(**kwargs):
        assert kwargs[field] is entity
        assert ('channel' if field == 'peer' else 'peer') not in kwargs
        requests.append(kwargs)
        return kwargs

    module.GetForumTopicsRequest = request
    module.GetForumTopicsByIDRequest = request
    monkeypatch.setitem(sys.modules, channels.__name__, channels)
    monkeypatch.setitem(sys.modules, messages.__name__, messages)
    tree = ast.parse((Path(__file__).parents[1] / 'tganalytics/mcp_server_read.py').read_text())
    function = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == 'tg_get_forum_topics')
    function.decorator_list = []
    old = SimpleNamespace(id=388, title='old', closed=False)
    current = SimpleNamespace(id=388, title='current', closed=True)
    safe = AsyncMock(side_effect=[SimpleNamespace(topics=[old], count=1), SimpleNamespace(topics=[current])])
    scope = {'ctx': SimpleNamespace(client=object(), get_manager=AsyncMock(return_value=SimpleNamespace(
        _resolve_target_entity=AsyncMock(return_value=entity)))), 'safe_call': safe}
    exec(compile(ast.Module(body=[function], type_ignores=[]), '<topic-reader>', 'exec'), scope)
    result = await scope['tg_get_forum_topics']('-100123', limit=999)
    assert requests[0]['limit'] == 100
    assert requests[1]['topics'] == [388]
    assert result['topics'][0]['closed'] is True
    assert result['topics'][0]['title'] == 'current'
    assert all(call.kwargs['operation_type'] == 'api' for call in safe.await_args_list)
