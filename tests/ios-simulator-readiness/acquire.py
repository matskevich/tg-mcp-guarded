"""One disposable public acquisition phase, separate from deny-all test execution.

SOURCE ONLY until workflow review. No credentials, provider/client/model calls,
installation, global caches or retry/job dispatch. Stops on unknown dependencies.
"""
import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import driver

FETCH_POLICY = '(version 1) (allow default) (deny network-inbound)'
HOSTS = ('github.com', 'codeload.github.com', 'release-assets.githubusercontent.com',
         'objects.githubusercontent.com', 'bcr.bazel.build', 'mirror.bazel.build',
         'storage.googleapis.com', 'static.crates.io', 'static.rust-lang.org')
MODULE_SHA = '1e9247e4b1ebeb2af5a832de8ee2383058bafaf1eff756bb30cdd18c07cdc8b5'
LOCK_SHA = '5aa73d0a2453115ac8dd7355e2e8947bea0a004a122b077b9c21afa27af98654'
ROOT_ORIGIN = 'https://github.com/TelegramMessenger/Telegram-iOS.git'
GIB = 1024 ** 3


def clean_environment():
    keep = ('HOME', 'PATH', 'LANG', 'DEVELOPER_DIR', 'RUNNER_TEMP', 'TMPDIR')
    env = {key: os.environ[key] for key in keep if key in os.environ}
    env.update(GIT_TERMINAL_PROMPT='0', GIT_CONFIG_GLOBAL='/dev/null', GIT_CONFIG_SYSTEM='/dev/null')
    return env


class Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def check_url(url):
    parsed = urllib.parse.urlsplit(url)
    if (parsed.scheme != 'https' or parsed.hostname not in HOSTS or parsed.username or parsed.password
            or parsed.port not in (443, None)):
        raise ValueError('unreviewed_public_dependency_origin')


def download_bazel(path):
    check_url(driver.BAZEL_URL)
    digest, count = hashlib.sha256(), 0
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), Redirects())
    with opener.open(driver.BAZEL_URL, timeout=30) as response, path.open('xb') as output:
        while data := response.read(1024 * 1024):
            count += len(data)
            if count > 96 * 1024 ** 2:
                raise ValueError('pinned_binary_wire_budget_exceeded')
            output.write(data)
            digest.update(data)
    if digest.hexdigest() != driver.BAZEL_SHA:
        raise ValueError('official_bazel_digest_mismatch')
    path.chmod(0o700)
    return count


def github_repository(url):
    if type(url) is not str or any(c.isspace() for c in url) or any(c in url for c in ('%', '\\')):
        raise ValueError('invalid_public_repository_origin')
    parsed = urllib.parse.urlsplit(url)
    parts = parsed.path.removeprefix('/').split('/')
    if (parsed.scheme != 'https' or parsed.netloc != 'github.com' or parsed.query or parsed.fragment
            or len(parts) != 2 or not re.fullmatch(r'[A-Za-z0-9-]+', parts[0])
            or not re.fullmatch(r'[A-Za-z0-9._-]+', parts[1])):
        raise ValueError('invalid_public_repository_origin')
    repo = parts[1].removesuffix('.git')
    if repo in ('', '.', '..'):
        raise ValueError('invalid_public_repository_origin')
    return 'https://github.com/' + parts[0] + '/' + repo + '.git'


def validate_submodule_path(module_path):
    if (type(module_path) is not str or not module_path or any(c.isspace() for c in module_path)
            or any(c in module_path for c in ('%', '\\', ':'))
            or any(part in ('', '.', '..', '.git') for part in module_path.split('/'))):
        raise ValueError('submodule_path_escape')


def resolve_submodule_url(parent_origin, url, *, expected_origin, parent_revision, module_path, gitlink_revision):
    parent = github_repository(parent_origin)
    if parent != github_repository(expected_origin):
        raise ValueError('submodule_parent_origin_mismatch')
    if any(type(sha) is not str or not re.fullmatch(r'[0-9a-f]{40}', sha) or sha == '0' * 40
           for sha in (parent_revision, gitlink_revision)):
        raise ValueError('submodule_revision_binding_required')
    validate_submodule_path(module_path)
    if type(url) is not str:
        raise ValueError('invalid_submodule_url')
    if url.startswith('../'):
        # Git treats the parent repository URL as a directory, unlike urljoin's
        # file base. Only a pinned sibling-repository declaration is enrolled:
        # no namespace escape, arbitrary path traversal or implicit host change.
        if not re.fullmatch(r'\.\./[A-Za-z0-9._-]+', url):
            raise ValueError('unreviewed_relative_submodule_form')
        url = parent.rsplit('/', 1)[0] + '/' + url[3:]
    return github_repository(url)


def optional_git(source, args):
    try:
        return driver.command(['git', *args], cwd=source).rstrip('\n')
    except subprocess.CalledProcessError as error:
        if error.returncode == 1:
            return None
        raise


def bound_submodules(source, expected_origin, expected_revision):
    source = Path(source).resolve()
    actual_origin = driver.command(['git', 'remote', 'get-url', 'origin'], cwd=source).rstrip('\n')
    if github_repository(actual_origin) != github_repository(expected_origin):
        raise ValueError('submodule_parent_origin_mismatch')
    if driver.command(['git', 'rev-parse', 'HEAD'], cwd=source).strip() != expected_revision:
        raise ValueError('submodule_parent_revision_mismatch')
    metadata = driver.command(['git', 'ls-tree', '-z', expected_revision, '--', '.gitmodules'], cwd=source)
    if not metadata:
        if (source / '.gitmodules').exists():
            raise ValueError('untracked_submodule_metadata')
        return []
    driver.command(['git', 'diff', '--quiet', expected_revision, '--', '.gitmodules'], cwd=source)
    driver.command(['git', 'diff', '--cached', '--quiet', expected_revision, '--', '.gitmodules'], cwd=source)
    rows = optional_git(source, ['config', '--blob', expected_revision + ':.gitmodules',
                                 '--get-regexp', r'^submodule\..*\.path$'])
    bindings, seen = [], set()
    for row in (rows or '').splitlines():
        key = row.split(None, 1)[0]
        path = driver.command(['git', 'config', '--blob', expected_revision + ':.gitmodules',
                               '--get', key], cwd=source).rstrip('\n')
        name = key.removeprefix('submodule.').removesuffix('.path')
        url = driver.command(['git', 'config', '--blob', expected_revision + ':.gitmodules',
                              '--get', 'submodule.' + name + '.url'], cwd=source).rstrip('\n')
        # Validate before passing a path to Git or following a filesystem path.
        validate_submodule_path(path)
        if path in seen or source not in (source / path).resolve().parents:
            raise ValueError('submodule_path_escape_or_duplicate')
        seen.add(path)
        entry = driver.command(['git', 'ls-tree', '-z', expected_revision, '--', path], cwd=source)
        entries = [item for item in entry.split('\0') if item]
        if len(entries) != 1:
            raise ValueError('submodule_gitlink_missing')
        fields, actual_path = entries[0].split('\t', 1)
        mode, kind, sha = fields.split()
        if mode != '160000' or kind != 'commit' or actual_path != path:
            raise ValueError('submodule_gitlink_required')
        driver.command(['git', 'diff', '--cached', '--quiet', expected_revision, '--', path], cwd=source)
        resolved = resolve_submodule_url(actual_origin, url, expected_origin=expected_origin,
            parent_revision=expected_revision, module_path=path, gitlink_revision=sha)
        override = optional_git(source, ['config', '--local', '--get', 'submodule.' + name + '.url'])
        if override is not None and github_repository(override) != resolved:
            raise ValueError('submodule_local_route_mismatch')
        # --get-url expands insteadOf and exits WITHOUT contacting the remote.
        effective = driver.command(['git', 'ls-remote', '--get-url', resolved], cwd=source).rstrip('\n')
        if github_repository(effective) != resolved:
            raise ValueError('submodule_effective_route_mismatch')
        bindings.append({'path': path, 'origin': resolved, 'revision': sha})
    return bindings


def exact_gitlink_plan(source, binding):
    """Fresh complete pinned snapshot, not remote HEAD/history or lazy blobs."""
    if type(binding) is not dict or set(binding) != {'path', 'origin', 'revision'}:
        raise ValueError('exact_gitlink_binding_required')
    validate_submodule_path(binding['path'])
    origin = github_repository(binding['origin'])
    revision = binding['revision']
    if type(revision) is not str or not re.fullmatch(r'[0-9a-f]{40}', revision) or revision == '0' * 40:
        raise ValueError('exact_gitlink_revision_required')
    parent = Path(source).resolve(strict=True)
    child = parent / binding['path']
    if parent not in child.resolve().parents or any(
            part.is_symlink() for part in [child, *child.parents] if part != parent and parent in part.parents):
        raise ValueError('submodule_path_escape')
    if child.exists() and (not child.is_dir() or any(child.iterdir())):
        raise ValueError('existing_gitlink_checkout_requires_reconciliation')
    # Registration is local metadata only; routing/pins were audited beforehand.
    # The explicit SHA fetch does not first download the remote default branch.
    return child, [
        ['git', '-C', str(parent), 'submodule', 'init', '--', binding['path']],
        ['git', 'init', '--template=', '--', str(child)],
        ['git', '-C', str(child), 'remote', 'add', 'origin', origin],
        ['git', '-C', str(child), '-c', 'credential.helper=', '-c', 'core.hooksPath=/dev/null',
         '-c', 'pack.threads=2', '-c', 'index.threads=2', 'fetch', '--depth=1', '--no-tags', '--no-recurse-submodules', 'origin', revision],
        ['git', '-C', str(child), '-c', 'core.hooksPath=/dev/null', '-c', 'submodule.recurse=false',
         'checkout', '--detach', revision],
    ]


def verify_exact_gitlink(child, binding):
    if (driver.command(['git', 'rev-parse', 'HEAD'], cwd=child).strip() != binding['revision']
            or driver.command(['git', 'rev-list', '--count', 'HEAD'], cwd=child).strip() != '1'
            or github_repository(driver.command(['git', 'remote', 'get-url', 'origin'], cwd=child).strip())
                != github_repository(binding['origin'])):
        raise ValueError('exact_gitlink_checkout_not_verified')
    driver.command(['git', 'diff', '--quiet', binding['revision'], '--'], cwd=child)
    driver.command(['git', 'diff', '--cached', '--quiet', binding['revision'], '--'], cwd=child)


def audit_source(source):
    if driver.command(['git', 'rev-parse', 'HEAD'], cwd=source).strip() != driver.UPSTREAM:
        raise ValueError('public_source_pin_mismatch')
    if driver.digest(source / 'MODULE.bazel') != MODULE_SHA or driver.digest(source / 'MODULE.bazel.lock') != LOCK_SHA:
        raise ValueError('public_dependency_manifest_drift')
    # Source URLs are public and pinned, not account/session/service endpoints.
    module = (source / 'MODULE.bazel').read_text()
    urls = re.findall(r'https://[^"\s]+', module)
    for url in urls:
        if 'github.com/' in url and not url.endswith('.git'):
            check_url(url)
    bindings = bound_submodules(source, ROOT_ORIGIN, driver.UPSTREAM)
    return {'module_sha256': MODULE_SHA, 'lock_sha256': LOCK_SHA, 'root_public_urls': len(urls),
            'bound_submodules': len(bindings)}


def downloader_policy():
    # Bazel9.2 UrlRewriterConfig: explicit allow takes precedence over block *.
    # Applies to its HTTP downloader, NOT a universal sandbox for repository code.
    return '\n'.join(['all_blocked_message Unreviewed dependency origin; stop without widening policy',
                      *['allow ' + host for host in HOSTS], 'block *', ''])


def run(root, version):
    if platform.system() != 'Darwin' or platform.machine() != 'arm64':
        raise ValueError('actual_standard_apple_runner_required')
    root = Path(root).resolve()
    root.mkdir(exist_ok=False)
    began = time.time()
    (root / 'job-budget.json').write_text(json.dumps({'at': began, 'seconds': 3600,
        'acquisition_seconds': 900, 'archive_cache_bytes': 3 * GIB, 'disk_reserve_bytes': 2 * GIB}) + '\n')
    # Child processes receive no inherited action token, secrets or proxy settings.
    os.environ.clear()
    os.environ.update(_CLEAN_ENV)
    memory = min(int(driver.command(['/usr/sbin/sysctl', '-n', 'hw.memsize']).strip()), 7 * GIB) - 2 * GIB
    if memory <= 0:
        raise ValueError('host_reserve_unavailable')
    tools = root / 'tools'
    tools.mkdir()
    bazel = tools / 'bazel-9.2.0-darwin-arm64'
    wire = download_bazel(bazel)
    source = root / 'upstream'
    # Public exact commit only. No auth helper/global config or implicit new branch.
    commands = [
        ['git', '-c', 'credential.helper=', 'clone', '--filter=blob:none', '--no-checkout',
         ROOT_ORIGIN, str(source)],
        ['git', '-C', str(source), '-c', 'credential.helper=', 'fetch', '--depth=1', 'origin', driver.UPSTREAM],
        ['git', '-C', str(source), '-c', 'credential.helper=', 'checkout', '--detach', driver.UPSTREAM],
    ]
    for index, argv in enumerate(commands):
        remaining = 900 - (time.time() - began)
        if remaining <= 0:
            raise ValueError('public_acquisition_deadline')
        driver.bounded_run(argv, root, root, 'source-' + str(index), memory, remaining,
                           network_policy=FETCH_POLICY, disk_root=root, disk_limit=8 * GIB, file_limit=512 * 1024 ** 2, public_acquisition_diagnostics=True)
    audit = audit_source(source)
    # Audit each nested transport BEFORE its first network use; no SSH/auth fallback.
    pending, visited = [(source, ROOT_ORIGIN, driver.UPSTREAM)], set()
    command_number = 0
    while pending:
        item, expected_origin, expected_revision = pending.pop()
        if item in visited:
            continue
        visited.add(item)
        if len(visited) > 256 or len(item.relative_to(source).parts) > 16:
            raise ValueError('public_submodule_scope_budget')
        bindings = bound_submodules(item, expected_origin, expected_revision)
        if not bindings:
            continue
        for binding in bindings:
            child, commands = exact_gitlink_plan(item, binding)
            metadata = {'mode': 'exact_gitlink_depth1_complete_tree', **binding, 'checkout_verified': False}
            context_path = root / ('gitlink-' + str(command_number + 1) + '.receipt.json')
            context_path.write_text(json.dumps(metadata, sort_keys=True) + '\n')
            for argv in commands:
                remaining = 900 - (time.time() - began)
                if remaining <= 0:
                    raise ValueError('public_acquisition_deadline')
                command_number += 1
                driver.bounded_run(argv, root, root, 'public-submodules-' + str(command_number), memory,
                    remaining, network_policy=FETCH_POLICY, disk_root=root, disk_limit=8 * GIB,
                    file_limit=512 * 1024 ** 2, public_acquisition_diagnostics=True)
            verify_exact_gitlink(child, binding)
            metadata['checkout_verified'] = True
            context_path.write_text(json.dumps(metadata, sort_keys=True) + '\n')
            pending.append((child, binding['origin'], binding['revision']))
    observed = driver.inspect(bazel, source)
    if version == 'installed-27':
        versions = sorted({r['version'] for r in observed['runtimes'] if r.get('isAvailable') is True
                           and re.fullmatch(r'27\.\d+(?:\.\d+)?', r.get('version', ''))},
                          key=lambda value: tuple(map(int, value.split('.'))))
        if not versions:
            raise ValueError('no_installed_27_runtime_no_install')
        version = versions[0]
    selected = driver.select_runtime(observed, version)
    (root / 'actual-inspect.json').write_text(json.dumps(observed, indent=2) + '\n')
    observed['lean_stream_required'] = True
    work = root / 'sim'
    manifest = driver.prepare(source, work, observed, version)
    (work / 'execution-start.json').write_text(json.dumps({'at': began}) + '\n')
    remaining = 900 - (time.time() - began)
    if remaining <= 0: raise ValueError('public_acquisition_deadline')
    driver.bounded_run([sys.executable, str(driver.HERE / 'lean_stream.py'), '--source', str(source),
        '--workspace', str(work), '--scoped-root', str(root), '--deadline', str(began + 900)],
        source, work, 'public-lean', memory, remaining, network_policy=FETCH_POLICY,
        disk_root=root, disk_limit=8 * GIB, file_limit=512 * 1024 ** 2,
        public_acquisition_diagnostics=True)
    manifest['lean_toolchain'] = json.loads((work / 'lean-binding.json').read_text())
    driver.lean_override(manifest)
    (work / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    policy = work / 'public-downloader.conf'
    policy.write_text(downloader_policy())
    fetch = [str(bazel), '--nosystem_rc', '--nohome_rc', '--batch',
        '--output_user_root=' + str(work / 'bazel-user'), 'fetch', '--lockfile_mode=error',
        '--override_module=build_configuration=' + str(work / 'configuration'),
        *driver.lean_override(manifest),
        '--repository_cache=' + str(work / 'repository-cache'), '--downloader_config=' + str(policy),
        '--', driver.PRIMITIVE, '//submodules/InstantPageUI:Issue89IPCProbe']
    driver.conserve_source(manifest)
    driver.bounded_run(fetch, source, work, 'public-closure', memory,
        max(1, 900 - (time.time() - began)), network_policy=FETCH_POLICY, cache_limit=3 * GIB, disk_root=root, disk_limit=8 * GIB, file_limit=512 * 1024 ** 2, public_acquisition_diagnostics=True)
    driver.lean_override(manifest)
    proof = driver.conserve_source(manifest)
    cache = work / 'repository-cache'
    files = [p for p in cache.rglob('*') if p.is_file() and not p.is_symlink()]
    if not files:
        raise ValueError('empty_dependency_cache_not_readiness')
    cached = sum(p.stat().st_size for p in files)
    if cached > 3 * GIB:
        raise ValueError('public_cache_budget_exceeded')
    result = {'public_source': audit, 'bazel_wire_bytes': wire, 'dependency_cache_bytes': cached,
        'dependency_cache_files': len(files), 'runtime': selected, 'conservation': proof,
        'readiness_accepted': False, 'closure_completeness': 'must_pass_deny_all_nofetch_analysis_next',
        'limits': {'acquisition_seconds': 900, 'job_seconds': 3600, 'jobs': 2,
                   'memory_monitor_is_not_kernel_aggregate_cap': True, 'memory_stop_bytes': memory,
                   'scoped_disk_stop_bytes': 8 * GIB, 'per_file_kernel_bytes': 512 * 1024 ** 2,
                   'cache_budget_is_not_exact_wire_accounting': True,
                   'downloader_allowlist_is_not_repository_code_sandbox': True}}
    (root / 'acquisition-receipt.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))


_CLEAN_ENV = clean_environment()
if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', required=True)
    parser.add_argument('--os-version', required=True)
    args = parser.parse_args()
    run(args.root, args.os_version)
