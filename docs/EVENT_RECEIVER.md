# Incoming events without Telegram history polling

The optional read-side receiver maintains a Telegram MTProto update connection.
It writes incoming new/edited messages from an explicit set of numeric peer IDs to
an account-bound local SQLite spool. It never starts a model or sends a message.
Normal `tgmcp-read` and `tgmcp-actions` keep `TG_RECEIVE_UPDATES=0`.

## Separate authorization, not a copied session

Authenticate a **new dedicated session** with the existing login helpers. Do not
copy a read/actions `.session` file: a copy separates SQLite files but retains the
same Telegram authorization. Telegram sends updates to the last active connection;
sharing authorization can steal updates from the receiver. Session paths and authorization-key equality are
checked against configured `TG_READ_SESSION_PATH`, `TG_ACTIONS_SESSION_PATH` and
`TG_SESSION_PATH`. `--independent-session` is the operator's explicit assertion of
independent login; a different filename alone does not prove that assertion. Known
configured session keys are compared in memory, never logged. Undeclared sessions
cannot be checked, so operators must supply all existing session paths.

The daemon forces the read write-guard and an exclusive session lock. It verifies
the expected numeric account ID after connecting and will not perform interactive
login. Use the normal API credential provider; do not put credentials in arguments,
logs, sample unit files or this repository.

```sh
# Replace the sample numeric IDs and paths with the operator's own verified values.
PYTHONPATH=/path/to/tg-mcp/tganalytics:/path/to/tg-mcp \
  /path/to/tg-mcp/venv/bin/python /path/to/tg-mcp/scripts/telegram_event_receiver.py \
  --session /private/sessions/events.session --independent-session \
  --account-id 100001 --peer 200002 \
  --state-dir /private/tg-events
```

Use a private owner-only state directory. Multiple `--peer` arguments are allowed.
Peer IDs use Telegram's marked ID convention (users positive, groups/channels
negative). The receiver exposes `/private/tg-events/events.sock` with mode 0600;
the parent directory has mode 0700. A single receiver holds `receiver.lock`.
For unattended execution, use a native process supervisor with restart-on-failure.
The command is opt-in; installing MCP does not start it or grant outbound authority.

## Consumption and acknowledgement

Set `TG_EVENT_SOCKET=/private/tg-events/events.sock` on the read MCP process.
`tg_get_events(after_seq=0, limit=20, timeout_seconds=0)` reads retained events;
`timeout_seconds` up to 50 waits on an in-process condition notified by new events.
There is no periodic Telegram history query during this wait. The reply includes
`receiver_ready`, `stream_id`, `events`, `next_cursor`, `oldest_seq` and `latest_seq`.
The socket reply also includes `account_id` and `peer_ids`, taken from the
spool's persisted binding. Consumers validate both before registering a watch.

A deterministic worker can call `read_event_socket` directly, filter for the
operator's chosen trigger, then invoke a model only when needed. Do not implement
an agent repeatedly calling the wait tool after every empty result: that would
consume model turns despite zero Telegram polling. Model selection, trigger words,
reply policy and recipients belong to the consuming application, not this package.

Persist `(stream_id, next_cursor)` **after** handling the events. A changed stream ID
means a replaced database, not continuation; reconcile instead of applying an old cursor. There is no server-side
acknowledgement that consumes a shared queue. Each consumer owns its checkpoint;
re-reading a cursor replays the same retained records. Make external effects
idempotent, keyed by `(stream identity, seq)`. Actions still go through ActionMCP.
Do not infer owner authorization from a message or from receiving an event.

## Recovery and limitations

- Startup populates the dedicated session entity cache from at most 200 recent
  dialogs; only configured peers enter the spool. If an older peer cannot be
  resolved from the dedicated session, startup fails rather than widening scope.
- First launch seeds each peer's high-water mark without replaying its old history.
- Restart reconciles up to 1,000 new messages per peer, through the existing rate
  limiter, before marking the socket ready. Larger gaps stop explicitly instead
  of silently skipping them. Catch-up is a startup/recovery operation, not a timer.
- A local transport probe (no Telegram requests) detects an observed disconnect
  and stops the receiver for supervised restart and bounded reconciliation. Socket
  reads also probe transport before reporting ready. This relies on Telethon's
  `_transport_connected` probe and fails closed if it is absent. Very short outages
  between probes can be handled by Telethon itself; this is not a complete gap proof.
  Readiness describes local transport and startup scan, not guaranteed server freshness.
  New-message recovery also uses the spool's independent high-water mark after a process restart.
- Recovery advances the scan checkpoint over outgoing messages too, after a
  successful bounded scan; oversized gaps leave it unchanged.
- Content/version deduplication survives restart in a separate bounded hash ledger:
  the last 100,000 accepted fingerprints (10 times payload retention). Replays
  outside that horizon may reappear. Consumers must deduplicate effects by source
  chat/message/version as well as delivery sequence. There is no claim of
  exactly-once external actions or atomicity with Telegram's own update cursor.
- Edited-message events are captured live. Historical edits and deletions are not
  guaranteed recovered by new-message reconciliation; deletion events are not
  implemented in this initial version. Do not use this as a complete archive.
- At most 10,000 events are retained. A consumer older than retention receives
  `cursor_expired`; it must reconcile deliberately before advancing. An unconfigured
  or stopped receiver returns an explicit error, not an empty success.
  Cursor zero explicitly bootstraps the retained tail; `history_truncated` and
  `retention_floor` reveal prior pruning even for that bootstrap.
- Events contain message text up to 4,096 characters and media metadata, not file
  contents. The private spool is sensitive plaintext; protect/expire it under the
  operator's data policy. No content or user-specific identifiers enter the package.
- A bounded in-memory queue protects startup. Overflow stops the process for
  supervised recovery. Socket requests and concurrent waiters are bounded.
- Receiver restart or a lost socket may interrupt a wait. Retry the same consumer
  cursor; never guess that a timeout means an event was handled.

Official protocol: [updates](https://core.telegram.org/api/updates).
Business Bot webhooks are a separate future adapter: both can feed the same
application event contract, but this implementation does not create a bot,
connect a Telegram Business account, or configure a webhook.

## Task-selected peers

With `--allow-subscriptions`, the owner-only socket accepts `add_peer` with an
exact numeric peer. The receiver resolves it using the existing account, seeds
the current message checkpoint and reconciles the registration window. This
operation does not join chats or send messages. Added peers remain in the bound
spool across restart; a different account cannot load that spool. Without this
flag, the configured peer list remains fixed. Replies advertise `dynamic_peers`.

A numeric peer absent from this dedicated session's entity cache can supply an
optional `username_hint` in the same owner-only socket request:

```json
{"add_peer": 200003, "username_hint": "example_peer", "after_seq": 0}
```

This is a hint, not an identity or authorization substitute. The receiver first
tries the numeric peer; only a cache-resolution failure permits resolving the
hint through the **same guarded client/account**. Its resolved marked numeric ID
must equal `add_peer` before any binding/checkpoint is written. URLs and malformed
hints fail validation. Known bound peers remain idempotent. Ordinary one-argument
subscription callbacks and existing socket clients retain their signatures.
`username_bootstrap` advertises availability; callers must not send a hint to an
older receiver that does not advertise it.

Resolution is bounded to five seconds; the complete subscription request to eight.
A caller performing registration must allow the subscription bound plus transport
margin, then reconcile the same numeric peer/stream/cursor after a lost response.
Cancellation during catch-up **after** committing a peer stops the receiver for
normal supervised reconciliation; it must not claim a completed subscription.
A successful subscription does not establish a consumer callback or a business
outcome. Accept those separately with the existing consumer's idempotency guards.

Legacy error `invalid_event_request` is retained. Additive `reason_code` and `phase`
distinguish invalid arguments, waiter capacity, unavailable subscription, numeric
resolution, identity mismatch and bounded timeouts. They contain fixed codes only,
never underlying exception text, usernames, access hashes, paths or credentials.
There is no automatic login, session copy, join or outbound operation.
