#!/bin/bash
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
export FIXTURE_WORK="${RUNNER_TEMP:?}/linked-discussion-offline"
export DEVELOPER_DIR=/Applications/Xcode_27.1.app/Contents/Developer
FIXTURE_RUNNER_HOME="${HOME:?}"
FIXTURE_TMPDIR="$FIXTURE_WORK/tmp/"
FIXTURE_CACHE="$FIXTURE_WORK/cache"
FIXTURE_CONFIG="$FIXTURE_WORK/config"
FIXTURE_SECURITY="$FIXTURE_WORK/security"
mkdir -p "$FIXTURE_TMPDIR" "$FIXTURE_CACHE" "$FIXTURE_CONFIG" "$FIXTURE_SECURITY" "$FIXTURE_WORK/evidence"
swiftpm_paths=(--cache-path "$FIXTURE_CACHE/swiftpm" --config-path "$FIXTURE_CONFIG/swiftpm" --security-path "$FIXTURE_SECURITY/swiftpm")
export GIT_TERMINAL_PROMPT=0
export GIT_CONFIG_GLOBAL=/dev/null
export GIT_CONFIG_SYSTEM=/dev/null
export PATH="$DEVELOPER_DIR/Toolchains/XcodeDefault.xctoolchain/usr/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export MAKEFLAGS=-j2 CMAKE_BUILD_PARALLEL_LEVEL=2
SDK="$(xcrun --sdk macosx --show-sdk-path)"
export SDKROOT="$SDK"
offline() {
  /usr/bin/sandbox-exec -p '(version 1) (allow default) (deny network*)' /usr/bin/env -i \
    HOME="$FIXTURE_RUNNER_HOME" TMPDIR="$FIXTURE_TMPDIR" XDG_CACHE_HOME="$FIXTURE_CACHE" \
    DEVELOPER_DIR="$DEVELOPER_DIR" SDKROOT="$SDK" PATH="$PATH" FIXTURE_WORK="$FIXTURE_WORK" \
    MAKEFLAGS=-j2 CMAKE_BUILD_PARALLEL_LEVEL=2 "$@"
}
resource() {
  df -h "$FIXTURE_WORK"
  python3 - <<'PY'
import os
v=os.statvfs(os.environ['FIXTURE_WORK'])
assert v.f_bavail*v.f_frsize >= 2*1024**3, 'standard runner has insufficient remaining disk; no paid upgrade'
PY
}
probe() {
  echo '::group::actual runner compiler and XCTest probes'
  uname -m; sw_vers; xcodebuild -version; xcrun swift --version
  sysctl -n hw.memsize; df -h "$FIXTURE_WORK"
  command -v cmake zstd python3 sandbox-exec
  offline python3 -c 'import os,sys; assert os.environ["HOME"] == sys.argv[1]; print("original runner HOME preserved")' "$FIXTURE_RUNNER_HOME"
  cat > "$FIXTURE_WORK/weak.swift" <<'SWIFT'
import Foundation
final class WeakBox {
    weak let value: NSObject?
    init(_ value: NSObject) { self.value = value }
}
let value = NSObject()
precondition(WeakBox(value).value === value)
SWIFT
  offline xcrun swiftc "$FIXTURE_WORK/weak.swift" -o "$FIXTURE_WORK/weak-probe"
  offline "$FIXTURE_WORK/weak-probe"
  mkdir -p "$FIXTURE_WORK/probe/Tests/ProbeTests"
  cat > "$FIXTURE_WORK/probe/Package.swift" <<'SWIFT'
// swift-tools-version:5.5
import PackageDescription
let package = Package(name: "Probe", targets: [.testTarget(name: "ProbeTests")])
SWIFT
  cat > "$FIXTURE_WORK/probe/Tests/ProbeTests/ProbeTests.swift" <<'SWIFT'
import XCTest
final class ProbeTests: XCTestCase {
    func testXCTestActuallyExecutes() { XCTAssertEqual(1 + 1, 2) }
}
SWIFT
  offline xcrun swift test --disable-sandbox "${swiftpm_paths[@]}" --scratch-path "$FIXTURE_WORK/probe-build" --package-path "$FIXTURE_WORK/probe" --skip-update --jobs 2
  offline python3 - <<'PY'
import errno, socket
try:
    socket.create_connection(('127.0.0.1',9),timeout=1)
except OSError as e:
    assert e.errno in (errno.EPERM, errno.EACCES), 'network denial not established'
    print('network-denied subprocess gate verified')
else:
    raise SystemExit('network unexpectedly available')
PY
  echo '::endgroup::'
}
prepare() {
  resource
  python3 "$HERE/prepare.py"
  cd "$FIXTURE_WORK"
  resource
  echo '::group::pinned dependency generation (network denied)'
  # Match the pinned generator command/outputs, disabling only SwiftPM's nested
  # manifest sandbox. The enclosing sandbox still denies all network access.
  api="$PWD/upstream/submodules/TelegramApi"
  generator_package="$PWD/upstream/build-system/SwiftTL"
  offline xcrun swift build -c release --disable-sandbox --jobs 2 "${swiftpm_paths[@]}" --scratch-path "$FIXTURE_WORK/generator-build" --package-path "$generator_package"
  generator="$(offline xcrun swift build -c release --disable-sandbox --jobs 2 "${swiftpm_paths[@]}" --scratch-path "$FIXTURE_WORK/generator-build" --package-path "$generator_package" --show-bin-path)/SwiftTL"
  test ! -e "$api/Sources/SwiftPMGenerated"
  test ! -e "$api/ObjC/SwiftPMGenerated"
  test ! -e "$api/Tests/SwiftPMGenerated"
  offline "$generator" "$api/swift_scheme.tl" "$api/Sources/SwiftPMGenerated" \
    --objc-output="$api/ObjC/SwiftPMGenerated" \
    --fixtures-output="$api/Tests/SwiftPMGenerated/SchemaFixtures.swift"
  cmake="$(command -v cmake)"
  flat="$PWD/deps/flatbuffers/flatbuffers-24.12.23"
  offline "$cmake" -S "$flat" -B "$PWD/deps/flat-build" -G 'Unix Makefiles' \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER="$(xcrun -f clang)" -DCMAKE_CXX_COMPILER="$(xcrun -f clang++)" \
    -DFLATBUFFERS_BUILD_TESTS=OFF -DFLATBUFFERS_BUILD_FLATLIB=OFF -DFLATBUFFERS_BUILD_SHAREDLIB=OFF \
    -DFLATBUFFERS_BUILD_GRPCTEST=OFF -DFLATBUFFERS_INSTALL=OFF -DFETCHCONTENT_FULLY_DISCONNECTED=ON
  offline "$cmake" --build "$PWD/deps/flat-build" --target flatc --parallel 2
  offline "$PWD/deps/flat-build/flatc" --version
  test "$(offline "$PWD/deps/flat-build/flatc" --version)" = 'flatc version 24.12.23'
  mkdir "$PWD/upstream/submodules/TelegramCore/FlatSerialization/Sources"
  offline /bin/sh "$PWD/upstream/submodules/TelegramCore/FlatSerialization/macOS/generate.sh" \
    --binary "$PWD/deps/flat-build/flatc" --output "$PWD/upstream/submodules/TelegramCore/FlatSerialization/Sources" \
    --input "$PWD/upstream/submodules/TelegramCore/FlatSerialization/Models"
  lean="$PWD/deps/lean/lean-4.34.1-darwin_aarch64"
  offline "$lean/bin/lean" --version
  offline "$lean/bin/lean" --version | grep -E 'version 4\.34\.1,.*commit 5045d005'
  # Only bound generator parallelism in a disposable execution copy. Do not edit
  # the pinned production/baseline source or the original generator.
  python3 - <<'PY'
from pathlib import Path
p=Path('upstream/submodules/TelegramCore/SyncCore/generate-swiftpm.sh')
s=p.read_text();old='xargs -P "$(sysctl -n hw.ncpu)"';assert s.count(old)==1
(p.parent/'.ci-bounded-generate.sh').write_text(s.replace(old,'xargs -P 2',1))
PY
  offline /usr/bin/env LEAN_TOOLCHAIN="$lean" /bin/bash "$PWD/upstream/submodules/TelegramCore/SyncCore/.ci-bounded-generate.sh"
  rm "$PWD/upstream/submodules/TelegramCore/SyncCore/.ci-bounded-generate.sh"
  python3 - <<'PY'
import hashlib,json
from pathlib import Path
roots=['submodules/TelegramApi/ObjC/SwiftPMGenerated','submodules/TelegramApi/Sources/SwiftPMGenerated','submodules/TelegramApi/Tests/SwiftPMGenerated','submodules/TelegramCore/FlatSerialization/Sources','submodules/TelegramCore/SyncCore/SwiftPMGenerated','submodules/TelegramCore/Sources/State/Core/SwiftPMGenerated']
up=Path('upstream');m={str(p.relative_to(up)):hashlib.sha256(p.read_bytes()).hexdigest()for r in roots for p in (up/r).rglob('*')if p.is_file()}
assert len(m)==917, ('generated manifest count',len(m))
Path('evidence/generated.json').write_text(json.dumps(m,sort_keys=True,indent=2))
print('generated entries',len(m),'manifest sha256',hashlib.sha256(Path('evidence/generated.json').read_bytes()).hexdigest())
PY
  test -z "$(git -C upstream status --porcelain)"
  offline /usr/bin/env LEAN_TOOLCHAIN="$lean" python3 "$HERE/model_support.py" generate
  echo '::endgroup::'
  resource
}
tests() {
  cd "$FIXTURE_WORK"
  core="$PWD/upstream/submodules/TelegramCore"
  baseline="$core/Tests/StateSync/ChannelTooLongOpenChatTests.swift"
  fixture="$core/Tests/StateSync/LinkedDiscussionRichHistoryTests.swift"
  test ! -e "$fixture"
  offline python3 "$HERE/model_support.py" register
  trap 'rm -f "$fixture"; offline python3 "$HERE/model_support.py" restore' EXIT
  test "$(shasum -a256 "$baseline" | cut -d' ' -f1)" = fa3b9a983d8d82c4e328d85034d49ac35ea1cede7c9748607de5cb919d496e5b
  echo '::group::unchanged upstream baseline (network denied)'
  offline /usr/bin/time -l xcrun swift test --disable-sandbox "${swiftpm_paths[@]}" --package-path "$core" \
    --scratch-path "$PWD/core-build" --skip-update --jobs 2 --filter ChannelTooLongOpenChatTests
  echo '::endgroup::'
  cp "$HERE/LinkedDiscussionRichHistoryTests.swift" "$fixture"
  test "$(shasum -a256 "$fixture" | cut -d' ' -f1)" = 4c42be7f1406deb77bf2453d7412e58b4b022292abe682683da37c77299b1993
  echo '::group::eight exact rich/history cases and decoder negative control (network denied)'
  offline /usr/bin/time -l xcrun swift test --disable-sandbox "${swiftpm_paths[@]}" --package-path "$core" \
    --scratch-path "$PWD/core-build" --skip-update --jobs 2 --filter LinkedDiscussionRichHistoryTests
  echo '::endgroup::'
  rm "$fixture"
  offline python3 "$HERE/model_support.py" restore
  trap - EXIT
  test -z "$(git -C upstream status --porcelain)"
  test "$(shasum -a256 "$baseline" | cut -d' ' -f1)" = fa3b9a983d8d82c4e328d85034d49ac35ea1cede7c9748607de5cb919d496e5b
  echo 'core-only gate complete; UIKit/full bubble/intended device NOT accepted'
}
case "${1:-}" in probe) probe;; prepare) prepare;; test) tests;; *) exit 2;; esac
