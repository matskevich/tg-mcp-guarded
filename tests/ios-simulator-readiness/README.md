# disposable simulator readiness and characterization

source preparation only. no workflow, push, job, download, simulator install or
apple execution is performed by adding these files. the accepted core run remains
46984846472 attempt 2 (2 unchanged baseline + 9 rich-history checks). neither
these linux tests nor that core result accepts a page, bubble or intended device.

## implemented route

`driver.py` is an executable test-only entrypoint alongside the existing core
harness. it never imports provider/telethon startup or production build tools.

- `inspect` reads the actual arm64 apple host, exact Xcode 27.1/sdk, an explicitly
  supplied preexisting Bazel 9.2.0 binary, actual installed simulator runtimes and
  device types, physical memory and genuine upstream resource input hashes. a
  missing/incorrect binary, unresolved resource or runtime fails closed. it does
  not execute bazelisk or fetch anything. the optional future disposable tool
  descriptor is the official `https://github.com/bazelbuild/bazel/releases/download/9.2.0/bazel-9.2.0-darwin-arm64`,
  sha256 `dd466352a3e4d3581b8898740ee1ff208866ccbe25f8d367c5dcb950219587e6`.
- `prepare` accepts only a clean disposable checkout at exact upstream
  `4334a025cfdfcbf10ed5d98d5f07914797e7c19f`. it creates a separate test-only
  `build_configuration` module and uses Bazel's per-command module override.
  production Make.py, production configuration and signing resolution stay intact.
  the original `Telegram/BUILD` supports an empty aps string (no push entitlement)
  and the existing `disableProvisioningProfiles` simulator switch. no certificate,
  profile, signing identity, enrollment, account or API permission is claimed.
  API id `0`/empty hash are **absent credentials**, solely compile constants for
  the unchanged real BuildConfig dependency; they cannot authorize a backend.
  these are not a stub BuildConfig library or a substitute app/account profile.
- preparation appends a separately named test-only runner/unit-test alias using
  the explicitly observed installed runtime, retaining the entire original BUILD
  prefix and its 26.5 runner. `27.x` is labelled characterization only. it adds
  the exact original primitive `75b318...` and exact core fixture `4c42be...`, plus
  one actual simulator XCTest/UIScreen IPC probe in its own test-only target.
  no original tests, assertions, resources or production implementations change.
- `commands` emits actual argv for unsigned simulator analysis, real IPC probe,
  primitive and the required full sync. no full-sync testFilter: all **four**
  original patterns remain old core, Lean core, SyncCore proofs/guards and runtime.
  jobs/build Swift parallelism and local tests are bounded to 2, test cache off,
  keep-going preserved. `--batch` avoids a persistent Bazel server; `--nofetch`
  fails if the exact dependency closure has not already been staged/reviewed.
- `execute` is future execution code, not execution authority. it rechecks the
  actual host/runtime, source/config/fixture hashes and independently tests both
  loopback and external egress denial, then runs the requested phase in the same
  deny-all-network sandbox. a successful actual IPC test is required before
  primitive/fullsync. no local-network exception/fallback is present; if simulator
  or XCTest needs one, retain the actual denial and review the minimal local-only
  delta before changing it. provider internet remains forbidden.
- resource receipts sample the owned command descendants plus all simulator/test
  helpers conservatively, enforce a measured RSS stop threshold with 2 GiB host
  reserve and a 2 GiB disk floor, and retain actual elapsed/disk/error output.
  phases share a one-hour execution deadline. sampling is **not** kernel OOM
  protection, shared helpers are not assumed owned, and only the newly created
  command's process group can be terminated on failure. no host services are
  stopped. actual cold closure size, full-family suitability and time remain
  unaccepted until measured on the selected standard host.
- `rollback` restores the exact original BUILD and removes only the three new
  test files after hash checks. drift/unknown stops rollback. no source history,
  production config, cache, account or ledger is reset.

## whole-source conservation correction

preparation records every original tracked file's byte/mode identity and initialized
submodule trees. before **each** execution and before/after rollback, the driver
requires the pinned HEAD, unchanged original index/tree/bytes, and exactly the
four known test-path mutations. production-file, original-test, HEAD or foreign
untracked drift denies execution and rollback while retaining foreign bytes.
ignored Bazel outputs remain outside original tracked source and are never reset.
post-execution conservation is checked too. no `production_changed=false` receipt
is emitted if conservation cannot be established. these are disposable single-job
checks, not a distributed atomicity guarantee against another writer.

minimal readiness analysis now covers the real IPC and primitive target graph;
the required fullsync phase retains its separate exact four original patterns.
no original test or assertion was removed by this measurement-scope change.

## deliberately separate gates

this new alias covers only the primitive/IPC target. the original full-sync
runners remain pinned to 26.5; `execute fullsync` requires that real runtime too.
27.x primitive success cannot replace that suite or intended-device acceptance.
preparing exact four-pattern argv is not a full-sync result. no filtered core
rerun is proposed. a future reviewed runner delta or actually installed 26.5 is
needed before that whole suite can execute; no simulator installation is allowed
by this source packet.

real localization uses upstream GenerateStrings plus original Localizable.strings
and the existing ChatListUI/ComposerHarness resource bundles, never a fake
PresentationStrings dictionary. this primitive does not instantiate those page
or bubble constructors. full V2 page and actual chat-bubble/apply/viewport fixtures
remain a later source scope after the present readiness/resource prerequisites.
no page/bubble result is inferred from layoutTextItem or this UIScreen IPC probe.

## source checks and future command interface

linux checks use a synthetic disposable source fixture and no apple tools:

```
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -c /dev/null --confcutdir=tests/ios-simulator-readiness -q tests/ios-simulator-readiness/test_driver.py tests/ios-simulator-readiness/test_acquire.py
```

future separately reviewed apple invocation (all paths are task-specific; the
original HOME is preserved):

```
python3 tests/ios-simulator-readiness/driver.py inspect --bazel "$FIXTURE_BAZEL" --source "$FIXTURE_UPSTREAM" > "$FIXTURE_REPORT"
python3 tests/ios-simulator-readiness/driver.py prepare --source "$FIXTURE_UPSTREAM" --workspace "$FIXTURE_SIM_WORK" --report "$FIXTURE_REPORT" --os-version 27.1
python3 tests/ios-simulator-readiness/driver.py commands --workspace "$FIXTURE_SIM_WORK"
python3 tests/ios-simulator-readiness/driver.py execute --workspace "$FIXTURE_SIM_WORK" --phase analysis
python3 tests/ios-simulator-readiness/driver.py execute --workspace "$FIXTURE_SIM_WORK" --phase ipc
python3 tests/ios-simulator-readiness/driver.py execute --workspace "$FIXTURE_SIM_WORK" --phase primitive
python3 tests/ios-simulator-readiness/driver.py rollback --workspace "$FIXTURE_SIM_WORK"
```

these commands have **not** been run on apple. no new CI job is authorized by
this file; actual cache/bootstrap/IPC/disk/time evidence and independent review
are required. the full issue89 rich/iOS outcome stays open.


## exact proposed one-job measurement workflow (not pushed or dispatched)

`.github/workflows/ios-linked-discussion-readiness.yml` is a concrete public-only
standard xcode-27 push workflow, one job, contents:read, existing pinned checkout
with credentials disabled, no inherited application secrets/cache/artifact plan,
60-minute external job timeout. it does not rerun the accepted core job. the
staged phases are public acquisition (15-minute cap), deny-all/no-fetch unsigned
analysis, actual simulator IPC with exact XCTest XML method validation, then the
unchanged primitive only if previous gates pass and the shared budget remains.
fullsync is deliberately not run by this readiness job: the four-pattern command
and real 26.5 prerequisite remain intact and unaccepted. no bubble result follows.

`acquire.py` implements the explicit public stage: process-scoped official Bazel
binary with exact SHA and 96 MiB streaming ceiling; exact public upstream commit;
audit each nested submodule's HTTPS GitHub transport before initialization;
exact MODULE/lock pins; existing real resources/runtime inventory; then bounded
Bazel fetch into this disposable command's own repository cache. its downloader
config allows only enumerated public dependency hosts and blocks unknown hosts.
no account/profile, credential helper, login, proxy inheritance, provider/model
call or global tool/cache install is part of this source. real HOME is unchanged.
27.x selection uses an actually observed installed runtime, never an assumed
26.5 installation. missing/empty/incomplete cache is not readiness: the next
network-denied `--nofetch --lockfile_mode=error` analysis must actually pass.

budget/enforcement proposal, explicit for independent review:

| boundary | proposed mechanism and limit |
| --- | --- |
| total elapsed | external job timeout 60 min plus shared execution-start deadline |
| public acquisition | external step timeout 15 min plus cumulative phase checks |
| official Bazel transfer | 96 MiB streaming byte ceiling, exact SHA, no retry/fallback |
| individual child-written file | kernel RLIMIT_FSIZE 512 MiB in a fresh wrapper before exec |
| archive cache | 3 GiB sampled stop threshold, verified again before leaving acquisition |
| scoped source/cache/build disk | proposed 8 GiB sampled stop plus 2 GiB free-volume reserve |
| memory | descendants + simulator helper RSS; stop at min(actual,7 GiB)-2 GiB |
| parallelism | 2 test/build/Swift/submodule jobs; no persistent Bazel server |
| tests/network | independent loopback + external deny probes; same deny-all sandbox |

**remaining enforcement gate:** sampled aggregate memory/disk/cache thresholds
are not kernel aggregate quotas or exact wire accounting. the downloader host
filter is not a universal sandbox for arbitrary repository-rule subprocesses;
only immutable reviewed dependency source is enrolled in the public stage.
this candidate must not be described as satisfying a stronger hard aggregate
network/memory guarantee. independent review182 accepts these honest stop limits
as bounded measurement; inventing aggregate kernel quotas is not a new task or
prerequisite. no source readiness/closure-fit guarantee or automatic execution
permission is inferred from this workflow file. after the narrow accepted-phase
correction is reviewed, the next boundary is one separately authorized bounded
readiness measurement, not another inventory. no push/job/download is performed
by this source correction.

all source tests are synthetic/Linux-only; no bootstrap or simulator call was
made. exact method-level XCTest XML evidence is mandatory, so an exit-zero run
with zero, unrelated or skipped tests fails. every source drift/timeout/unknown
origin/missing cache/resource failure stops without a job rerun or paid upgrade.


## accepted-phase prerequisite correction

`ipc.receipt.json` remains raw process diagnostics. exit zero alone cannot open a
later phase. only after fresh exact XCTest XML, post-execution whole-source
conservation and unchanged manifest succeed does the driver atomically save
`ipc.accepted.json`. it binds the manifest digest, selected runtime, exact XML
proof and raw receipt hash. primitive/fullsync reread and verify that acceptance
and the current XML before launching any new process. their original runtime and
source guards still apply. analysis/fullsync raw diagnostics are not minted as
selected-XCTest or full-suite acceptance.

before a new phase attempt, prior canonical acceptance is moved to inert history,
even if that attempt later fails a precheck. missing/bad/skipped/unchanged stale
XML or failed conservation cannot leave reusable success. raw diagnostics remain
separate. this is a local disposable-job receipt protocol, not an actual simulator
result or a distributed attestation. no original fixtures/tests/assertions change.


## pinned relative-submodule correction after actual measurement183

run47009510663 stopped at the literal URL audit before prepare: the immutable
upstream root declares `../tgcalls.git`, gitlink
`9437d612ae67620d25ae5cbd96c91ed0f831ed5a`. this is a legitimate Git sibling
URL, not an owner-account or Telegram fault. analysis/IPC/primitive did not run;
cleanup success alone was not rollback/conservation acceptance.

acquisition now validates the exact parent HTTPS GitHub repository and HEAD,
reads declarations from its committed `.gitmodules`, checks working/index
metadata and the actual `160000 commit` gitlink, and binds nested traversal to
that resolved origin/revision. sibling `../name` resolution uses Git's repository-
as-directory semantics in the same owner namespace. unknown traversal forms,
namespace escapes, SSH, credentials, queries/fragments and other hosts deny.
explicit pinned absolute HTTPS GitHub declarations retain their prior scope.
local submodule URL overrides and `insteadOf` effective routes must name the same
repository; `git ls-remote --get-url` is metadata-only and contacts no remote.
no upstream URL or global config is rewritten and no downloader origin is added.

tests use disposable repositories and compare the pinned sibling and a nested
case with actual network-free `git submodule init`. this source correction is
not a second measurement: no push, job, bootstrap fetch or actual submodule
initialization is authorized until independent review. phase acceptance and
all reviewed resource/network controls remain unchanged.

### public acquisition failure diagnostics

Only enrolled clean public acquisition phases opt into failure diagnostics. Before
raising on a child exit or sampled stop, the driver persists a failure JSON and
prints one escaped JSON line: exit/stop reason, whole-output SHA256/byte counts,
and the last 4096 bytes per stream (sanitized, explicitly truncated). It reads the
already-open child descriptors, never a supplied file path; unavailable/changed
outputs and persistence failure remain explicit. This is scoped diagnostics, not
a universal secret filter. Normal tests and other phases do not export output.
No argv/environment or arbitrary owner files are logged. Existing resource,
network, source-conservation and accepted-phase gates remain unchanged.

The terminal public-submodules-1 exit from run47014417046 has no exported stderr;
its cause remains unknown. New diagnostics cannot recover that ephemeral output.

### exact gitlink depth-one acquisition candidate (source only)

The existing unqualified `submodule update --init` fetched default-branch/history
before reaching the pinned child. The reviewed alternative registers each audited
binding locally, initializes a fresh child repo, and fetches **only its exact
40-hex parent gitlink** with `--depth=1 --no-tags --no-recurse-submodules`, then
checks out and verifies that SHA/count1/clean tracked contents. Nested repositories
still pass the existing origin/revision/relative-URL/gitlink audit BEFORE fetching.
Existing/nonempty/symlink/uncertain checkouts are refused, never reset or retried.
No remote-HEAD fallback, unshallow, alternate pin, partial-clone filter or lazy blob
fetch is used. All blobs/assets/licenses of every pinned tree remain present;
no submodule/target/test/model file is removed. A pin that the server refuses or a
required large blob still stops under the original limits, without fallback.

This is a history-scope change, not a proof of hosted pack size or UI readiness.
Source metadata for pinned tinyasr58acbfdfd73e31523f4d9ec80b9aae3c0e582f49
reports39 blobs,263706009 logical bytes and largest34192850bytes. This does not
measure a Git pack, wire bytes, historical run187's failing file or another child.
The current snapshot fits logically below512MiB; actual acquisition must still be
measured under the SAME limit. No file/quota/reserve/time/network widening is made.

Pinned4334 `third-party/tinyasr/BUILD` references the C/Rust sources and lists model
assets for host tests; that observation is NOT authority to remove models or claim
they are absent from the full transitive UI graph. `InstantPageUITestsLib` retains
its entire real production dependency graph and TelegramCore, and MODULE retains
all four local rules overrides. This candidate keeps all source snapshots instead
of approximating a reduced dependency closure. History/tag-dependent generation,
if any, remains an explicit future analysis/build gate; it is not stubbed.

Git contract: [fetch full-hex refspec/depth/no-tags](https://git-scm.com/docs/git-fetch/2.43.0).
Offline fixtures run real Git2.43 init/fetch (no clone/network): old all-history
fetch fails an isolated128KiB file limit, while fetching an older exact pin with
its complete required tree passes; full-history vs shallow tracked snapshots match.
A genuinely large required snapshot fails the same guard and remains unreconciled.
Nested bindings, foreign bytes, wrong routes/pins and source conservation are tested.
The fixture cap is a controlled counterexample, not a production policy proposal.

Existing60min job/900s acquisition,512MiB per-file kernel guard, sampled family/
disk/cache bounds, public failure diagnostics, outer deny-all/nofetch analysis and
fresh-XCTest accepted-phase guards remain. No push/job/download is authorized by
this source candidate; another independent review is required before measurement.


## pinned Lean stream quarantine candidate (source199)

this source candidate leaves the physical `RLIMIT_FSIZE` 512 MiB guard unchanged.
the exact incoming archive is independently bounded to **562038070 bytes** and
SHA256 `65f22a4f047738ec742667b3247e836a86ebf06eabc12655c3dee00637e37866`.
no compressed archive is materialized or split/reassembled. an installed `zstd`
decoder pipes the same whole artifact into a private `.pending` tree. every file
retains both an explicit 512 MiB member bound and the inherited kernel guard.
the original 900-second acquisition, 8 GiB sampled scoped disk, 3 GiB sampled
cache, 2 GiB free-volume reserve and sampled family-memory bounds remain intact.
this is not a new aggregate kernel quota or a wire/resource-fit guarantee.

all members are retained for accepted archives; absolute/escaping paths,
case/Unicode aliases including implicit parents, links, special/sparse files,
privileged modes and conflicting repository metadata fail closed. links are
**rejected**, not followed or omitted. actual archive member/type inventory and
extraction footprint are unknown; a required link or oversized member would be
a genuine incompatibility, not permission to discard or substitute it. PAX
metadata bodies are bounded to 1 MiB before allocation. unexpected decoded
trailing data is rejected; whole-input size/hash also binds concatenated frames.

no extracted executable is run during verification. only complete stream EOF,
exact whole SHA/byte count, successful decoder exit and complete tree manifest
permit atomic directory publication. the unchanged pinned
`build-system/lean/lean_toolchain.BUILD` and an empty local workspace marker are
added after verification. failures retain unpublished quarantine for diagnosis;
existing destination/quarantine requires reconciliation, never automatic retry
or cleanup. synthetic publication failure tests preserve that unknown boundary.

new acquisition manifests require the pinned helper and certified tree; missing
binding cannot fall back to HTTP acquisition. the exact local repository override
`+http_archive+lean_toolchain` is supplied to fetch and all four deny-all/nofetch
phases. full file/mode/tree/certificate verification occurs before each phase
and after execution before phase acceptance. historical manifests without this
new opt-in remain historical; they do not prove this candidate was loaded.
rollback is code-only before any acquisition; no runtime installation is included.

scaled synthetic tests use the already installed local `zstd`, no real archive,
compiler, provider or network. the local Bazel binary is absent, so actual Bazel
repository/label resolution is **unproved** despite pinned option/source review
and argv coverage. real archive verification, complete-tree fit, actual Apple
consumer/analysis/IPC/primitive, fullsync 26.5, full bubble and intended iOS remain
unaccepted. independent review precedes any real acquisition/job/push.


## resource observation provenance candidate (source204)

actual run47040971752 passed Lean stream, public closure and deny-all/nofetch
analysis. IPC stopped with `resource_observation_unavailable`; the underlying
historical exception is unknown. no OOM/cap/test assertion inference is made.
this candidate adds source-only attribution, not an automatic retry or a claim
that a transient `du`/file race caused that failure.

receipts retain the stop and add a fixed vocabulary: `ps_capture`, `ps_parse`,
`statvfs`, `du_capture`, `du_parse`, `cache_prepare`, `cache_scan`, `cache_stat`;
allowlisted exception class/errno, fixed command id/exit, bounded observed output
byte counts and allowlisted reason codes. no exception message, raw command
output, argv, path, environment, process name, token or account data is exported.
English diagnostic classification uses only fixed phrase-to-code mappings;
unknown diagnostics stay unknown. JSON strings contain no raw workflow commands.

only fixed `ps`/`du` subprocesses are enrolled. pipe capture stops at 1 MiB ps
stdout / 16 KiB du stdout / 4 KiB stderr and the existing 30-second command
timeout. exceeding a bound is unavailable, never truncation into a valid sample.
only those newly owned command processes are killed on command failure; shared
simulator helpers remain measurement-only. existing fixture process-group stop
semantics and the physical 512 MiB kernel wrapper are unchanged.

malformed/duplicate/negative process rows or a missing current owned root stop.
PID0 kernel rows are valid; exited descendants contribute no stale RSS, while
current descendants and shared helpers continue to count. `du` must return one
nonnegative size row. statvfs must supply real valid integers. cache traversal
uses explicit scandir/stat errors, no silent glob disappearance; missing root,
scan/stat failure, unsupported type or a 30-second/one-million-entry observation
bound stops. symlinks are not followed. a real empty cache directory is created
before the owned phase starts, so initial creation is measured, not a missing
cache zero fallback. disappearance thereafter remains unavailable.

there are no retries, cached estimates, zero fallbacks, sampler removal, target
changes or resource/phase-budget increases. successful observations still drive
the original memory/disk/cache/reserve/time stop conditions. bounded synthetic
pipe/parse/disappearance and owned-process stop fixtures cover only this source
contract; a new Apple measurement requires separate independent review. IPC/XML,
primitive, fullsync26.5, full bubble and intended iOS outcome remain open.


## fresh sampled-disk candidate (source207, historical v1)

source217 below supersedes the whole-pass retry mechanism; this section retains
the prior v1 evidence and its non-atomic sampled-stop scope.

actual205 established fixed `du` exit1/missing-entry, not the specific vanished
path, root-vs-descendant or historical race cause. this candidate changes the
enrolled scoped-disk mechanism; fixed `du` remains only a compatibility/comparison
helper in source fixtures. no active phase falls back to it after a failed sample.

one directory descriptor pins the existing own scoped root for the whole owned
phase. root type/device/inode/owner and current pathname binding are rechecked;
root replacement, absence, permission ambiguity or unavailable descriptor APIs
stop. descriptor-relative nofollow stat/open traverses within that device. directory
FDs are closed, aren't inherited by children and have a 64-level observation bound.
no payload is opened: symlinks count only their own allocation; FIFO/socket/device
nodes count their metadata allocation without opening them. unknown types, cross
mount/device boundaries or missing allocation fields stop rather than omit nodes.

accounting uses unique device/inode `st_blocks * 512`, including directories and
symlink nodes, rounded up to KiB like the previous `du -sk`; hard links count once.
logical sparse size is not substituted for allocation. sources:
[Python stat/scandir contracts](https://docs.python.org/3/library/os.html) and
[Apple du defaults/block/hard-link contract](https://github.com/apple-oss-distributions/file_cmds/blob/main/du/du.1).
this does not measure unique APFS shared extents or enforce a kernel aggregate quota.

on a listed descendant's ENOENT, an independent descriptor-relative read must
confirm absence (or prove an inode replacement). a bare ENOENT followed by the
same inode is ambiguous and stops. only verified descendant churn discards the
ENTIRE partial pass and permits one fresh traversal. both passes share the same
30-second / one-million-entry bound, never reusing partial totals or old successful
values. repeated churn, cardinality/depth/time bounds, permission and I/O errors
stop. a disappearing/replaced root is never rebound or resampled. known invalid
root binding also suppresses receipt writes into a replacement pathname; a bounded
fixed-vocabulary JSON diagnostic is emitted to the existing stdout instead.
this is a known-binding check, not an atomic filesystem transaction guarantee.

successful samples report passes, verified churn counts, metadata changes, node
count, elapsed window and root-binding verification without names/paths. regular
sizes can change during the window; the last observed allocation is used. directory
metadata changes are explicit diagnostics, not a fictional atomic snapshot. a file
created after that directory's enumeration may enter the NEXT fresh sample; the
original periodic sampled threshold contract remains, not an instantaneous upper
bound. no value is borrowed from a prior sample on failure. a receipt may retain
latest-completed-sample history but labels whether the current iteration completed.

controlled small filesystem delete/create/rename/replacement tests exercise real
mutations at deterministic read boundaries, plus missing/root/symlink/permission/I/O
and genuine configured-threshold stop cases. private Linux native comparison uses
an installed-compiler test-only syscall barrier bound to one disposable root inode:
real du sees owned file removal and exits1; the FD observer discards that partial
pass and completes a fresh exact-current sample with installed-du parity. this is
not evidence of historical205/203 cause, Apple/APFS acceptance or an authorization
to retry any job. all original memory/cache/statvfs/kernel-file/network/Lean/phase
XML/sourceconservation/rollback/deadline limits remain. no source push, job, real
archive/toolchain acquisition or runtime installation belongs to source207.

### enrolled synthetic XCTest failure diagnostics (source210)

IPC/primitive only, separately from public-acquisition diagnostics. `execute`
constructs an exact manifest/source/fixture/config/driver-bound scope after the
existing runtime, conservation and network-denial guards. Exact Bazel command,
`DENY` sandbox and physical 512 MiB wrapper must match. No caller path, target,
log-reader CLI, analysis/fullsync permit or account/provider authorization is added.
Both output streams use anonymous owned regular FDs. Before and after reading,
the scope rechecks root identities, manifest/driver hashes, fixture/config bytes,
whole original source conservation and verified Lean binding. Changed/unavailable
identity suppresses content; it never becomes a zero/stale observation or success.

On child failure/stop or missing/invalid/stale XML, the same existing FD reader
hashes the complete bounded stream and keeps at most 4 KiB per tail, with a shared
10 s read-acceptance deadline also bounded by remaining phase time. UID/type/size,
ctime/mtime/size/inode stability are checked; changed/oversize/unreadable/deadline
outputs are explicitly unavailable. Credential-shaped strings, local paths and
command/environment-shaped lines are suppressed. This is a fixed synthetic,
no-account source contract, **not** a general secret classifier or permission to
export another process/phase's logs. Original HOME and clean child environment
remain unchanged. The deadline is checked between file reads, not syscall
preemption or additional job budget.

Only the fixed XCTest target's `test.xml` may be inspected. Bazel's alias must
resolve within this owned workspace's `bazel-user`; nofollow directory/file FDs,
UID/type, 64-component depth and 1 MiB bounds apply. XML diagnostic output is only
hash/bytes/freshness, fixed target, method-presence boolean and bounded counts;
no XML text/attributes/test names or arbitrary artifacts. Missing/corrupt,
non-UTF8/entity XML, foreign/changed/unreadable files remain unknown. Diagnostic
counts are never selected-test acceptance; existing fresh exact method/XML,
postconservation and accepted-phase checks remain authoritative.

A single escaped `SYNTHETIC_XCTEST_FAILURE` JSON line is printed before the
existing failure is raised, and an exclusive owned mode-0600 receipt is fsynced
under a new per-failure filename. No artifact-upload workflow change. Root-binding
failure prevents persistence; unavailable diagnostics do not relax phase failure.
Public acquisition keeps its own explicit permit. All resource, graph, network,
source conservation and code-only rollback controls remain unchanged. No Apple
execution or historical UI208 IPC3 cause is established by these source fixtures.

## local inventory sampled-window candidate (source217, historical v2)

source220 below supersedes stable-metadata rejection with the original
observational sampled policy; this section retains the reviewed v2 evidence.

Source only; no new run, publication or Darwin-fit claim. UI214 stopped honestly
at `disk_walk/volatility_bound`: two independently verified absences exhausted
v1's two **whole-tree** visits. Their directories/causal pattern were not exported;
the new controlled cases do not prove that UI214 would pass this candidate.

V2 constructs a separate ledger for each complete local directory visit. On
proved absence/replacement/metadata change, that directory's entire unfinished
ledger (including completed descendants from that attempt) is discarded. One
fresh local rescan per directory identity is permitted **across the whole current
sample**; stable completed sibling ledgers are retained inside that sample. No
contribution leaves an aborted subtree, no prior sample is consulted. Re-entry
from an ancestor retry does not renew a directory's churn-rescan allowance.
Ancestor re-enumeration may revisit children, charging the same shared entry/time
limits; this is not unlimited global retry or a per-directory fresh deadline.

The parent FD stays pinned during each visit. Every child name is checked before
and after processing, opened directories must match their named identity, and
the returned child metadata must match its parent's final lookup before merge.
A directory's complete enumeration must finish with an unchanged directory
signature. A creation during that enumeration therefore requires a fresh local
inventory; replacement/rename cannot commit a detached parent's contribution.
Symlink payloads remain unvisited. Unknown ENOENT, permission/IO/ambiguity and
unsupported/root changes still stop. No incomplete sum is accepted as zero or
as an estimate, and continuous unmeasurable local churn still fails closed.

Completed ledgers merge by `(device,inode)`. Equal hardlinks count once; different
ctime/type identities are not guessed to be equal generations and require a
fresh complete containing inventory or stop. Duplicate directory identities
fail closed. Each regular/non-directory entry conservatively uses the maximum
allocated blocks observed before/after that entry; a shrink may therefore cause
an honest conservative false stop. Directory blocks come from the completed
stable visit. Final unique contributions are summed/rounded only after the root
visit completes. All work, including discarded scans, shares the original pinned
root UID/dev/nofollow, **30 s / 1M visits / depth64** limits. Deadlines are checked
between syscalls, not hard syscall preemption. Other resources/targets/network/
archive/physical512MiB/8GiB/cache3GiB/memory/reserve/time guards are unchanged.

**Coverage boundary:** `ledger_complete` means every contribution belongs to a
complete stable local membership visit in this fresh bounded sample. It does
not mean a consistent global snapshot or upper bound over every instant of the
whole window. Creation/growth **after** a completed local visit can enter the
NEXT fresh sample, as under the accepted sampled-stop contract. The candidate
exports `global_instant_or_window_upper_bound: false`; a deterministic negative
exhibits this limit. No sampled traversal can prove that stronger property
against unrestricted concurrent writers without another synchronization/snapshot
boundary. If acceptance requires that stronger bound, this candidate is gated;
no policy weakening, snapshot service, writer pause or quota change is implied.

Real controlled own Linux delete/rename/create cases in two independent
subtrees: exact v1 stops on its second verified absence; v2 completes with two
local rescans, complete ledger and installed-du parity/repeat. Two repeated
absences in one still-unmeasurable directory stop; old/candidate comparisons and
scaled native-loop threshold/physical-wrapper evidence live in the private
source packet. Fixtures cover hardlinks/sparse/symlinks, parent replacement,
creation boundaries, changed inode generations, unknown faults, root changes,
shared limits and code-only cold rollback. These are source/controlled proofs,
not Apple/IPC/XCTest/fullbubble/device or historical-cause acceptance.

## observational sampled-policy reconciliation (source220)

Original6b/v1 treated a valid observed directory-metadata change as volatility,
not missing identity or failure. Reviewed621b/v2 introduced mandatory stable
directory/child signatures: controlled ordinary creation after enumeration can
exhaust two visits. UI219's exact callsite/names were not exported; that fixture
is a policy counterexample, not historical attribution.

V3 retains complete **observational enumerations**, not stable membership. Valid
metadata change of an identity-bound directory is counted; creation after its
enumeration may enter the next fresh sample under the original policy. Holding
the child directory FD **through** the final parent-name/binding confirmation
prevents closing the inode pin before that comparison. Child metadata can evolve
while its inode stays alive: this is not evidence that the inode was reused.
The child-root contribution uses max observed allocated blocks and is updated
before merging, without dropping descendants. Root/parent identity replacement,
unknown IO/permission/ambiguous absence and incompatible inode generations still
require a complete local rescan or fail closed, using the same single per-identity
rescan allowance in shared30s/1M/depth64. No extra global scans or error ignores.

Regular entries retain max before/after observed blocks, hardlinks count once,
and ctime/type conflict across merged aliases remains generation-ambiguous.
Duplicate directory identities still fail. No partial ledger from a failed
lookup enters the total; no prior sample/unknown zero is used. Sampled metadata
fingerprints are not a transactional filesystem version or global upper bound.
The result labels `complete_observational_enumerations_not_stable_membership`
and `global_instant_or_window_upper_bound: false`; it never calls nonstable
membership stable. Stronger snapshot/quiescence/quota semantics are not installed.

Only fixed counters distinguish known `directory_membership`, `child_metadata`,
`file_metadata` observations and churn origins `entry_absence`,
`entry_replacement`, `parent_binding`, `inode_generation` (or an unspecified
internal fixture). No field values, names/paths, exception text or broader log
read/export permission are added. All existing physical/resource/network/Lean/
archive/graph/assertion/XML/conservation/rollback controls remain unchanged.

The 1 MiB invalid-XML fixture stays byte-for-byte unchanged. Four explicit compact
pytest IDs avoid oversized automatic IDs becoming `PYTEST_CURRENT_TEST` and
E2BIG at a small Git invocation under pytest7.4.3. No subprocess environment is
stripped as a fix. Tests check payload bytes, bounded IDs and a real Git child
under the actual current-test environment. Existing pytest7.4.3/Python3.12.3 and
pytest9.2.0 profiles are available locally; Python3.11.18 coverage remains a
separate gap unless actually run. No dependency/interpreter download/new venv,
CI rewrite, source publication or next measurement is authorized by this packet.

## measured ledger ownership candidate (source223)

Source only; no new publication/CI/Darwin run. UI221's exact lower operation
inside its 30 s bound remains unknown. Controlled own Linux ext4 trees measured
**before** changing the algorithm establish a separate, reproducible cost: a
32-level/10k-node chain executes 330594 merge calls while a wide tree of similar
cardinality mostly spends time in stat/validation. This does not identify an
APFS or actual UI221 hotspot. Separate unprofiled alternating-order runs and
fixed-function aggregate profiles avoid calling profiler overhead native speed.

The candidate consumes exclusive **same-sample** ledgers small-to-large. All
records have already passed entry/identity/allocation validation in their
complete observational visits. Combining with an empty map transfers ownership
in O(1); otherwise only the smaller map's records are merged into the larger
using the UNCHANGED generation/type/directory-conflict/max-block check. A
compatible hardlink union/max is commutative; incompatible records still deny
that attempt. Alias input maps are invalid. No cached previous-sample ledger or
public arbitrary-map input is introduced. If a parent lookup or merge fails,
the entire attempt's owned map is discarded, even when it adopted a child's map.

This removes redundant record copies through each ancestor, not metadata reads.
Root checks, entry lookups, validation, child FD lifetime/parent binding, depth
and entry accounting remain unchanged. Actual merged records retain their bound
check; O(1) transfer has checks before/after instead of checks for nonexistent
copy work. Final acceptance still checks the shared30s/1M/depth64. The guard
methods/merge itself have identical AST; controlled profiles assert identical
stat/fstat/open/close, root-check, validation and entry-call counts. Deep native
fixtures verify one record move/account per node, repeat freshness and duparity.

The private packet includes baseline/candidate wide/deep/balanced/hardlink and
~100k-entry measurements. Deep cost improves materially; shallow/hardlink gains
are small or noisy, not a universal throughput promise. No Linux fit becomes
Darwin fit, no larger budget/longer cadence or resource allowance is inferred.
All original numeric/file/network/archive/graph/assertion/XML/conservation/
rollback guards and observational-policy boundaries remain. Unknown faults,
continuous unmeasurable churn, generation ambiguity and invalid roots still stop.
Only fixed `method`/`ledger_merge_strategy` metadata identifies the algorithm;
no new runtime log reader, paths, names, environment or private data export.
