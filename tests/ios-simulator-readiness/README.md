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
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -c /dev/null --confcutdir=tests/ios-simulator-readiness -q tests/ios-simulator-readiness/test_driver.py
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
