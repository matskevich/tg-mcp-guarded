"""Disposable test-only SwiftPM counterpart of the pinned Bazel model targets.

No upstream source is redistributed here. Read the pinned checkout at runtime,
use its generator, and restore the exact test manifest after the offline tests.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

REVISION = "4334a025cfdfcbf10ed5d98d5f07914797e7c19f"
PINS = {
    "submodules/TelegramCore/Package.swift": "1693d578a01676e6efd60e6eea6d0b9501fd8195dd869db8df4e5db2b777db30",
    "submodules/TelegramCore/BUILD": "f72ec391e9032563377634474ef43c8a978deaca88c562b2e78a5574dd0b666a",
    "submodules/TelegramCore/SyncCore/BUILD": "5cec9f8dc8d7a0663f200927ffbccb9d8b1d89437f29f96648e275ea81479e17",
    "submodules/TelegramCore/SyncCore/Bindings/ModelSpec.lean": "9b9e4ea6b5ff3d2845f5dd936146f22e1128fbae8c76cf1df6f0549c2ed05cdc",
    "submodules/TelegramCore/SyncCore/Bindings/Main.lean": "378de0bedfeada0c24a48ec86bce526fc1ab43b9f737cb590f0ecba1d06327bf",
    "build-system/lean/lean_build.py": "a61c2c4788c15646ef77ae9eb7b8f4ebb6d90700d94c75f230975397076ab85f",
    "submodules/TelegramCore/SyncCore/Host/lean_sync_model_host.c": "4fa9b2f6d12aae595560355a38fd79a2af6fb3388f61288a2a439da63ed10a32",
    "submodules/TelegramCore/SyncCore/Host/lean_sync_model_host.h": "bdb151565e171cc875ef13ba4ab0cd0c6f39bd0a53bf96a1ea52cdc4344bd0e6",
}
PACKAGE = '''// swift-tools-version:5.5
// CI test-only counterpart of the pinned SyncCore/BUILD LeanSyncModelC target.
import PackageDescription
let package = Package(
    name: "LinkedDiscussionModelSupport",
    platforms: [.macOS(.v10_13)],
    products: [.library(name: "LeanSyncModelC", targets: ["LeanSyncModelC"])],
    dependencies: [.package(name: "LeanSyncCore", path: "../upstream/submodules/TelegramCore/SyncCore")],
    targets: [.target(
        name: "LeanSyncModelC",
        dependencies: [.product(name: "LeanSyncCoreC", package: "LeanSyncCore")],
        path: "Generated", sources: ["src"], publicHeadersPath: "include",
        cSettings: [.headerSearchPath("include"),
                    .unsafeFlags(["-O3", "-DNDEBUG", "-fstack-clash-protection", "-ffp-contract=off", "-fdata-sections", "-ffunction-sections", "-w"])])])
'''


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def tree(p):
    return {str(f.relative_to(p)): digest(f) for f in sorted(p.rglob("*")) if f.is_file()}


def source_check(up):
    for name, sha in PINS.items():
        assert digest(up / name) == sha, ("pinned source drift", name)


def modules(build, target):
    match = re.search(r'name = "%s",.*?srcs = \[(.*?)\]' % re.escape(target), build, re.S)
    assert match, target
    paths = re.findall(r'"([^"]+)\.lean"', match[1])
    assert paths and len(paths) == len(set(paths)), target
    assert all(not x.startswith("/") and ".." not in Path(x).parts for x in paths)
    return paths


def plan(root):
    up = root / "upstream"
    source_check(up)
    core = up / "submodules/TelegramCore/SyncCore"
    model = root / "model-support"
    work = model / "work"
    lean = Path(os.environ["LEAN_TOOLCHAIN"]) / "bin/lean"
    driver = up / "build-system/lean/lean_build.py"
    search = str(work / "olean") + ":" + str(core / ".swiftpm-work/olean")
    build = (core / "BUILD").read_text()
    model_modules = modules(build, "SyncModelLean")
    assert modules(build, "ModelBindingsLean") == ["Bindings/ModelSpec"]
    commands = []

    def compile(source_root, module, emit_c=False):
        command = [sys.executable, str(driver), "compile-module", "--lean", str(lean),
                   "--root", str(source_root), "--src", str(source_root / (module + ".lean")),
                   "--olean", str(work / "olean" / (module + ".olean")),
                   "--ilean", str(work / "olean" / (module + ".ilean")), "--lean-path", search]
        if emit_c:
            # Bazel's model does NOT rewrite stdlib initializers to the core shaker.
            command += ["--c", str(work / "c" / (module.replace("/", ".") + ".c")),
                        "--allowed-imports", "Init,Std.Data.HashMap,Std.Data.HashSet,SyncCore,Model"]
        commands.append(command)

    for module in model_modules:
        compile(core, module, True)
    compile(core / "Bindings", "ModelSpec")
    gen = work / "gen"
    commands.append([str(lean), "--run", str(core / "Bindings/Main.lean"),
                     "--sysroot", str(lean.parent.parent), "--spec-module", "ModelSpec",
                     "--spec", "Bindings.modelSpec", "--out-lean", str(gen / "SyncModelExport.lean"),
                     "--out-h", str(gen / "SyncModelBindings.h"),
                     "--out-c", str(gen / "SyncModelBindings.c"),
                     "--out-swift", str(gen / "SyncModelBindings.swift")])
    compile(gen, "SyncModelExport", True)
    return commands, search, model_modules


def generate(root):
    up = root / "upstream"
    assert subprocess.check_output(["git", "-C", str(up), "rev-parse", "HEAD"], text=True).strip() == REVISION
    commands, search, model_modules = plan(root)
    model = root / "model-support"
    assert not model.exists(), "do not overwrite an unknown generation"
    for directory in ("work/olean", "work/c", "work/gen", "Generated/src", "Generated/include"):
        (model / directory).mkdir(parents=True)
    for command in commands:
        subprocess.run(command, env={**os.environ, "LEAN_PATH": search}, check=True)
    core = up / "submodules/TelegramCore/SyncCore"
    for f in sorted((model / "work/c").glob("*.c")) + [model / "work/gen/SyncModelBindings.c", core / "Host/lean_sync_model_host.c"]:
        destination = model / "Generated/src" / f.name
        assert not destination.exists()
        shutil.copyfile(f, destination)
    for f in [model / "work/gen/SyncModelBindings.h", core / "Host/lean_sync_model_host.h"]:
        shutil.copyfile(f, model / "Generated/include" / f.name)
    (model / "Package.swift").write_text(PACKAGE)
    evidence = {"revision": REVISION, "model_modules": model_modules, "commands": commands,
                "generated": tree(model / "Generated"), "swift_sha256": digest(model / "work/gen/SyncModelBindings.swift")}
    (root / "evidence/model-generated.json").write_text(json.dumps(evidence, indent=2))
    print("test-only model generated", len(evidence["generated"]), "files", flush=True)


def overlay(original):
    dep = '        .package(name: "LeanSyncCore", path: "./SyncCore"),'
    old = '            dependencies: ["TelegramCore"],'
    assert original.count(dep) == original.count(old) == 1
    add = '\n        .package(name: "LinkedDiscussionModelSupport", path: "../../../model-support"),'
    new = '''            dependencies: ["TelegramCore",
                           .product(name: "LeanSyncCoreC", package: "LeanSyncCore"),
                           .product(name: "LeanSyncModelC", package: "LinkedDiscussionModelSupport")],'''
    changed = original.replace(dep, dep + add).replace(old, new)
    assert changed.replace(dep + add, dep).replace(new, old) == original
    return changed


def register(root):
    up = root / "upstream"
    source_check(up)
    core = up / "submodules/TelegramCore"
    package = core / "Package.swift"
    generated = core / "Tests/StateSync/SyncModelBindings.swift"
    state = root / "evidence/model-registration.json"
    assert not state.exists() and not generated.exists()
    original = package.read_text()
    changed = overlay(original)
    source = root / "model-support/work/gen/SyncModelBindings.swift"
    record = {"original": original, "overlay_sha256": hashlib.sha256(changed.encode()).hexdigest(),
              "tests": tree(core / "Tests"), "sources": tree(core / "Sources"), "swift_sha256": digest(source)}
    state.write_text(json.dumps(record, indent=2))
    shutil.copyfile(source, generated)
    package.write_text(changed)
    print("test-only module and generated model bindings registered; existing test bytes retained", flush=True)


def restore(root):
    core = root / "upstream/submodules/TelegramCore"
    state = root / "evidence/model-registration.json"
    record = json.loads(state.read_text())
    package = core / "Package.swift"
    generated = core / "Tests/StateSync/SyncModelBindings.swift"
    assert digest(package) == record["overlay_sha256"], "unknown manifest change; preserve it"
    assert digest(generated) == record["swift_sha256"], "unknown generated binding change; preserve it"
    generated.unlink()
    package.write_text(record["original"])
    assert tree(core / "Tests") == record["tests"], "upstream tests changed"
    assert tree(core / "Sources") == record["sources"], "upstream production sources changed"
    source_check(root / "upstream")
    print("exact original test roster, production sources and manifest restored", flush=True)


if __name__ == "__main__":
    root = Path(os.environ["FIXTURE_WORK"])
    command = sys.argv[1]
    if command == "plan":
        commands, search, model_modules = plan(root)
        print(json.dumps({"commands": commands, "lean_path": search, "model_modules": model_modules}, indent=2))
    else:
        {"generate": generate, "register": register, "restore": restore}[command](root)
