# reaction protocol compatibility

telegram now returns messages.Messages constructor 0x1d73e7ea for exact-message reads. telethon 1.40 cannot decode it. reaction acknowledgement reads the current message before sending, so this failure leaves no reaction even when dialogue intake and the task executor are working.

pin telethon 1.46.0 in the provider environment. preserve the existing action process, session identity, credential runtime, allowlist, preview/confirmation and independent readback. updating provider source alone does not update an installed dialogue consumer: check its action_python and reaction_reader routes.

a failed pre-send read is distinct from an unknown mutation. reconcile the exact message before resuming; do not repeat a write solely because a reserved acknowledgement row exists. the current runtime reserves before the provider pre-read, so reserved is not proof that a reaction was sent. keep the prior error receipt when reconciliation or repair succeeds.

source checks: reactions, action policy and direct-write guards pass under the new dependency. live deployment evidence belongs in private consumer receipts; broad messaging release acceptance remains separate.

read and action consumers that reuse an authenticated session must be aligned,
including native facades and cold-start aliases. a per-dialogue interpreter
upgrade does not establish that alignment. after an upgrade, reconnect old
read-only processes; retire action processes only after reconciling their
pending and unknown effects. do not kill an unknown write to refresh its schema.

`make install` and the generated transfer installer run
`python scripts/check_protocol_compatibility.py` after installation. this checks
the pinned version and actual constructors without opening a session. pair pip
with the same python interpreter. a failed check stops installation; it is not
an empty telegram result. real account/target reads and guarded write acceptance
remain separate from this offline check.

the requirements-only preflight rejects a stale checkout pin below 1.46 before
pip runs. this prevents a failed check from occurring only after downgrading a
working environment. post-install checking still validates the actual imports.
