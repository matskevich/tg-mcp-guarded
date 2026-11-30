from types import SimpleNamespace as S
from unittest.mock import AsyncMock, Mock

import pytest

from mcp_reactions import register_actions, read_reactions


def namespace(own=None):
    tools = {}
    class MCP:
        def tool(self):
            def register(fn):
                tools[fn.__name__] = fn
                return fn
            return register
    entity = S()
    ctx = S(client=S(get_messages=Mock(), download_media=Mock()), get_manager=AsyncMock(return_value=S(
        _resolve_read_entity=AsyncMock(return_value=entity),
        _resolve_target_entity=AsyncMock(return_value=entity))))
    reactions = None if own is None else S(results=[S(reaction=S(emoticon=own), chosen_order=0)])
    safe = AsyncMock(return_value=S(id=42, reactions=reactions))
    ns = {'mcp': MCP(), 'ctx': ctx, 'safe_call': safe,
          '_check_action_preconditions': Mock(return_value=(True, None)),
          '_blocked': lambda error, **kw: {'success': False, 'error': error, **kw},
          '_normalize_target': str, '_hash_payload': lambda p: repr(p),
          '_approval_gate': Mock(return_value=(True, None, {'approval_code': 'test'})),
          '_check_recent_duplicate': Mock(return_value=(False, 0)),
          '_mark_action_executed': Mock()}
    register_actions(ns)
    return ns, tools['tg_acknowledge_message']


@pytest.mark.asyncio
async def test_dry_run_never_calls_telegram():
    ns, fn = namespace()
    assert (await fn('20', 42, '👾'))['approval_code'] == 'test'
    ns['safe_call'].assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize('gate', ['_check_action_preconditions', '_approval_gate'])
async def test_action_gates_block_before_rpc(gate):
    ns, fn = namespace()
    ns[gate].return_value = (False, 'blocked') if gate.endswith('preconditions') else (False, 'blocked', None)
    assert not (await fn('20', 42, '👾', dry_run=False))['success']
    ns['safe_call'].assert_not_called()


@pytest.mark.asyncio
async def test_existing_human_reaction_preserved():
    ns, fn = namespace('❤')
    result = await fn('20', 42, '👾', dry_run=False)
    assert result['preserved_existing'] and not result['written']
    assert ns['safe_call'].await_count == 1
    ns['_mark_action_executed'].assert_not_called()


@pytest.mark.asyncio
async def test_write_uses_limiter_and_fences_before_rpc():
    ns, fn = namespace()
    async def call(*args, **kw):
        if kw['operation_type'] == 'group_msg':
            ns['_mark_action_executed'].assert_called_once()
            assert type(args[1]).__name__ == 'SendReactionRequest'
            raise TimeoutError()
        return S(id=42, reactions=None)
    ns['safe_call'].side_effect = call
    assert (await fn('20', 42, '👾', dry_run=False))['reconciliation_required']


@pytest.mark.asyncio
async def test_missing_message_is_unknown_not_empty_reactions():
    ns, _ = namespace()
    ns['safe_call'].return_value = None
    with pytest.raises(ValueError, match='unavailable'):
        await read_reactions(ns, '20', 42)


@pytest.mark.asyncio
async def test_dog_uses_verified_custom_emoji_and_normal_approval():
    from telethon.tl.types import DocumentAttributeCustomEmoji, InputStickerSetEmpty, ReactionCustomEmoji
    ns, fn = namespace()
    calls = []
    async def call(*args, **kw):
        request = args[1]
        calls.append(type(request).__name__)
        if type(request).__name__ == 'GetStickerSetRequest':
            return S(documents=[])
        if type(request).__name__ == 'SearchCustomEmojiRequest':
            return S(document_id=[99, 10])
        if type(request).__name__ == 'GetCustomEmojiDocumentsRequest':
            return [S(id=10, mime_type="image/webp", attributes=[DocumentAttributeCustomEmoji(
                alt='🐶', stickerset=InputStickerSetEmpty())])]
        if kw['operation_type'] == 'group_msg':
            assert isinstance(request.reaction[0], ReactionCustomEmoji)
            assert request.reaction[0].document_id == 10
            ns['_mark_action_executed'].assert_called_once()
            return S()
        return S(id=42, reactions=None)
    ns['safe_call'].side_effect = call
    preview = await fn('20', 42, '🐶')
    assert preview['dry_run']
    assert 'SendReactionRequest' not in calls
    result = await fn('20', 42, '🐶', dry_run=False, confirm=True, approval_code='test')
    assert result['success'] and result['written']
    assert calls.count('SendReactionRequest') == 1


@pytest.mark.asyncio
async def test_custom_reaction_readback_resolves_actual_dog_alt():
    from telethon.tl.types import DocumentAttributeCustomEmoji, InputStickerSetEmpty, ReactionCustomEmoji
    ns, _ = namespace()
    ns['safe_call'].side_effect = [
        S(id=42, reactions=S(results=[S(reaction=ReactionCustomEmoji(document_id=10), chosen_order=0)])),
        [S(id=10, mime_type="image/webp", attributes=[DocumentAttributeCustomEmoji(alt='🐶', stickerset=InputStickerSetEmpty())])]]
    result = await read_reactions(ns, '20', 42)
    assert result['own_reactions'] == ['🐶']
    assert result['own_custom_emoji_ids'] == [10]


@pytest.mark.asyncio
async def test_static_dog_selected_and_existing_looping_dog_migrated():
    from telethon.tl.types import DocumentAttributeCustomEmoji, InputStickerSetEmpty, ReactionCustomEmoji
    from mcp_reactions import dog_document
    ns, fn = namespace()
    def doc(i, mime):
        return S(id=i, mime_type=mime, attributes=[DocumentAttributeCustomEmoji(
            alt='🐶', stickerset=InputStickerSetEmpty())])
    async def call(*args, **kw):
        request = args[1]
        name = type(request).__name__
        if name == 'GetStickerSetRequest':
            return S(documents=[])
        if name == 'SearchCustomEmojiRequest':
            return S(document_id=[10, 99])
        if name == 'GetCustomEmojiDocumentsRequest':
            return [doc(10, 'application/x-tgsticker')] if request.document_id == [10] else [doc(10, 'application/x-tgsticker'), doc(99, 'image/webp')]
        if name == 'SendReactionRequest':
            assert request.reaction[0].document_id == 99
            return S()
        return S(id=42, reactions=S(results=[S(reaction=ReactionCustomEmoji(document_id=10), chosen_order=0)]))
    ns['safe_call'].side_effect = call
    assert await dog_document(ns) == 99
    result = await fn('20', 42, '🐶', dry_run=False, confirm=True)
    assert result['written']


@pytest.mark.asyncio
async def test_animated_only_search_is_explicit_gap_not_animation_fallback():
    from telethon.tl.types import DocumentAttributeCustomEmoji, InputStickerSetEmpty
    from mcp_reactions import dog_document
    ns, _ = namespace()
    ns['safe_call'].side_effect = [S(documents=[]), S(document_id=[10]), [S(id=10, mime_type='video/webm',
        attributes=[DocumentAttributeCustomEmoji(alt='🐶', stickerset=InputStickerSetEmpty())])]]
    with pytest.raises(ValueError, match='static_dog_custom_emoji_unavailable'):
        await dog_document(ns)


@pytest.mark.asyncio
async def test_official_still_dog_pack_avoids_looping_search():
    from telethon.tl.types import DocumentAttributeCustomEmoji, InputStickerSetEmpty
    from mcp_reactions import dog_document
    ns, _ = namespace()
    ns['safe_call'].return_value = S(documents=[S(id=123, mime_type='image/webp',
        attributes=[DocumentAttributeCustomEmoji(alt='🐶', stickerset=InputStickerSetEmpty())])])
    assert await dog_document(ns) == 123
    assert ns['safe_call'].await_count == 1
    assert type(ns['safe_call'].call_args.args[1]).__name__ == 'GetStickerSetRequest'


@pytest.mark.asyncio
@pytest.mark.parametrize('animated,expected', [(False, True), (True, False)])
async def test_tgs_static_vector_checks_actual_properties(animated, expected):
    import gzip, json
    from mcp_reactions import document_is_static
    ns, _ = namespace()
    vector = {'ip': 0, 'op': 60, 'layers': [{'ip': 0, 'op': 60,
              'ks': {'p': {'a': int(animated), 'k': [0, 0]}}}]}
    ns['safe_call'].return_value = gzip.compress(json.dumps(vector).encode())
    assert await document_is_static(ns, S(mime_type='application/x-tgsticker')) is expected
