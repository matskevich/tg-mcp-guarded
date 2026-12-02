# history read outcomes

`tg_get_messages` keeps its existing inputs and, for successful reads, the
`count` and `messages` fields. `read_outcome` adds the version 1 contract:

| status | meaning |
| --- | --- |
| `ok` | the provider returned projected messages |
| `empty` | the history iteration completed with no matching projected messages |
| `unavailable` | resolution, transport, account, cooldown or provider failure |
| `denied` | an explicit peer-access or local policy denial |
| `not_found` | the provider explicitly reported an unoccupied username during resolution |

Only `ok` and `empty` have `source_read=true`. Other outcomes raise a native
MCP tool error (`isError=true`), with a JSON object in its error text containing
`error` and `read_outcome`. They never return a successful `count=0`. Error
text contains fixed reason/stage codes, not exception messages, bodies, session
paths or credentials. Generic manager failures are `provider_error` at stage
`manager`; they are not guessed to be authorization denials.

An empty bounded history is not proof that any particular message existed,
was deleted or remains available. Service-only messages that the established
projection omits may also yield `empty`. A failed partial iteration discards
its partial list. A returned message from a different peer fails closed.
Only an explicit username resolution result is `not_found`; unresolved local
entities are `unavailable/peer_unresolved`. No message deletion/retention status
is inferred or added by this tool.

Python `GroupManager.get_messages` still returns a list on success, including
`[]` for a completed empty read. Its previous false-empty failure behavior is
replaced by `MessageReadError`; callers must preserve that failure instead of
wrapping it back into `[]`. Other operations using the shared resolver keep
their default behavior. This change adds no retry, session, account or write
authority and retains the existing safe-call and cooldown path. Cancellation
propagates unchanged.

## consumer boundaries

The stdio read server uses `group: string`. The separate hosted private-read
server uses `chat_id: integer`, verifies its pinned account/dialog, and already
raises native tool errors on provider failure. It does not call this history
manager. Do not copy schemas or claim this source patch deployed there.
Transparent MCP proxies must preserve the error bit and the versioned payload;
catalog discovery is not invocation acceptance.

The current provider may contain private resolver, media and rich-message
projection changes. Port only the reviewed history/resolver/MCP hunks and the
new outcome helper onto exact current preimages; never replace the whole module
or a working package with the clean source checkout. Existing upstream limiter
logs are a separate layer and are not rewritten by this patch. The new result
and its added history log do not interpolate raw exceptions.

Accept a rollout through the configured consumer: account readback, cold
entrypoint, a genuine successful read and any naturally observed failure.
Inject faults only into isolated fixtures, not the live Telegram service.
An on-disk hash is not attestation of an already running Python method. Preserve
old process/launcher/module pins and use code-only rollback without restoring
session, limiter or action ledgers. Reverting to old code restores its known
false-empty limitation; it does not prove source health.
