"""Fetch only pinned public sources/dependencies in a disposable CI workspace."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import subprocess
import stat
import tarfile
import unicodedata
import urllib.request
import zipfile

HERE = Path(__file__).resolve().parent
PINS = json.loads((HERE / "pins.json").read_text())
ROOT = Path(os.environ["FIXTURE_WORK"])
UP = ROOT / "upstream"


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def git(*args):
    return run("git", "-c", "credential.helper=", *args)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fetch(url, dest, expected):
    assert url.startswith("https://github.com/")
    with urllib.request.urlopen(url, timeout=120) as response, dest.open("wb") as out:
        while part := response.read(1024 * 1024):
            out.write(part)
    assert digest(dest) == expected, "dependency archive digest mismatch"
    print("dependency", dest.name, expected, dest.stat().st_size, flush=True)


def checkout():
    git("clone", "--filter=blob:none", "--depth=1", "--no-checkout", PINS["upstream_repository"], str(UP))
    git("-C", str(UP), "fetch", "--depth=1", "origin", PINS["upstream_revision"])
    git("-C", str(UP), "sparse-checkout", "init", "--cone")
    packages = {"submodules/TelegramCore", "build-system/SwiftTL"}
    pending = list(packages)
    extras = {"build-system/lean", "third-party/lean-runtime"}
    while pending:
        package = pending.pop()
        text = git("-C", str(UP), "show", f"{PINS['upstream_revision']}:{package}/Package.swift")
        # Ignore upstream's commented remote-package template, not real dependencies.
        text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
        text = re.sub(r"(?m)^\s*//.*$", "", text)
        assert not re.search(r"\.package\([^)]*\burl\s*:", text, re.S), "unreviewed remote SwiftPM dependency"
        for path in re.findall(r'\bpath\s*:\s*"([^"]+)"', text):
            rel = posixpath.normpath(posixpath.join(package, path))
            assert not rel.startswith("../") and not rel.startswith("/"), "source path escape"
            if not (rel == package or rel.startswith(package + "/")):
                extras.add(rel)
            exists = subprocess.run(["git", "-C", str(UP), "cat-file", "-e", f"{PINS['upstream_revision']}:{rel}/Package.swift"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
            if exists and rel not in packages:
                packages.add(rel)
                pending.append(rel)
    git("-C", str(UP), "sparse-checkout", "set", "--cone", *sorted(packages | extras))
    git("-C", str(UP), "checkout", "--detach", PINS["upstream_revision"])
    assert git("-C", str(UP), "rev-parse", "HEAD") == PINS["upstream_revision"]
    baseline = UP / "submodules/TelegramCore/Tests/StateSync/ChannelTooLongOpenChatTests.swift"
    assert digest(baseline) == PINS["baseline_sha256"]
    (ROOT / "source-paths.json").write_text(json.dumps({"packages": sorted(packages), "extra": sorted(extras)}, indent=2))
    print("upstream", PINS["upstream_revision"], "package_count", len(packages), flush=True)


def extract():
    module = (UP / "MODULE.bazel").read_text()
    deps = ROOT / "deps"
    deps.mkdir()
    for key, name, filename in [("lean", "lean_toolchain", "lean.tar.zst"), ("flatbuffers", "flatbuffers_zip", "flatbuffers.zip")]:
        stanza = re.search(rf'(?m)^    name = "{name}",\n(.*?)^\)', module, re.S)[1]
        url = re.search(r'urls = \["([^"]+)"\]', stanza)[1]
        expected = re.search(r'sha256 = "([a-f0-9]{64})"', stanza)[1]
        assert expected == PINS[key]["archive_sha256"]
        archive = deps / filename
        fetch(url, archive, expected)
        destination = deps / key
        destination.mkdir()
        expected_root = "lean-4.34.1-darwin_aarch64" if key == "lean" else "flatbuffers-24.12.23"
        seen = set()
        def safe(member):
            path = PurePosixPath(member)
            assert path.parts and path.parts[0] == expected_root and ".." not in path.parts and "\\" not in member
            canonical = unicodedata.normalize("NFD", str(path)).casefold()
            assert canonical not in seen, "duplicate archive path"
            seen.add(canonical)
            return path
        if key == "lean":
            # No external extraction tool install; runner-provided zstd only.
            with subprocess.Popen(["zstd", "-dc", str(archive)], stdout=subprocess.PIPE) as z:
                with tarfile.open(fileobj=z.stdout, mode="r|") as tar:
                    total = 0
                    for member in tar:
                        safe(member.name)
                        assert member.isfile() or member.isdir(), "unsupported archive member"
                        total += member.size
                        assert total < 12 * 1024**3, "dependency exceeds standard-runner disk budget"
                        tar.extract(member, destination, filter="data")
                assert z.wait() == 0
        else:
            with zipfile.ZipFile(archive) as z:
                assert sum(x.file_size for x in z.infolist()) < 100 * 1024**2
                regular, links = [], {}
                paths = []
                for member in z.infolist():
                    path = safe(member.filename)
                    paths.append(path)
                    mode = stat.S_IFMT(member.external_attr >> 16)
                    if mode == stat.S_IFLNK:
                        target = z.read(member).decode("utf-8")
                        normalized = posixpath.normpath(posixpath.join(str(path.parent), target))
                        assert not PurePosixPath(target).is_absolute()
                        assert normalized == expected_root or normalized.startswith(expected_root + "/")
                        links[path] = target
                    else:
                        assert mode in (0, stat.S_IFDIR, stat.S_IFREG), "unsupported zip type"
                        regular.append(member)
                for path in paths:
                    assert not any(parent in links for parent in path.parents), "archive entry below a link"
                z.extractall(destination, members=regular)
                for path, target in links.items():
                    (destination / path).symlink_to(target)
        archive.unlink()  # only this verified disposable archive, no cache/artifact plan changes


checkout()
extract()
