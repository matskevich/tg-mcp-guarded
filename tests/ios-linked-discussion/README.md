# pinned offline linked-discussion core test

This standalone synthetic regression fixture and runner are newly authored test
code under the repository MIT license. No upstream source or BUILD patch is
redistributed here. CI obtains Telegram-iOS at the exact public commit in
`pins.json`; its source and dependency notices/licenses remain intact and are
not relicensed. No upstream binaries, private logs, messages or account data are
published. Only a disposable CI checkout receives the new test file.

The one test-only standard `xcode-27` job first verifies the actual installed
compiler's `weak let` behavior and executes a tiny XCTest package. It then uses
pinned public upstream/Lean/FlatBuffers sources, unchanged upstream baseline,
and the exact synthetic eight-case core/history fixture plus decoder negative
control. Dependency generation and all tests run with network denied and an
isolated environment, without credentials or Telegram calls. Swift/CMake and
Lean standard-library generation parallelism is bounded to two. The job expires
at sixty minutes and does not request larger/private runners or upload/cache
artifacts.

It characterizes ordinary/rich x peer/reply-thread x initial/history-hole using
12086 deterministically generated characters and example.invalid URLs. It does
not show that the modeled history hole caused any production failure. Core
success does not accept UIKit primitives, a chat bubble or an intended-device
viewport. Production code, real sessions and provider action policies are not
changed. Source/compiler/dependency failures remain failures; the pinned
baseline is never rewritten to make the fixture pass.
