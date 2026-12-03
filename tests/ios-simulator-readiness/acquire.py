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
    gitmodules = source / '.gitmodules'
    if gitmodules.exists():
        result = driver.command(['git', 'config', '--file', '.gitmodules', '--get-regexp', r'^submodule\..*\.url$'], cwd=source)
        for row in result.splitlines():
            url = row.split(None, 1)[1]
            if not url.startswith('https://github.com/'):
                raise ValueError('unreviewed_submodule_transport_no_auth_fallback')
    return {'module_sha256': MODULE_SHA, 'lock_sha256': LOCK_SHA, 'root_public_urls': len(urls)}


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
         'https://github.com/TelegramMessenger/Telegram-iOS.git', str(source)],
        ['git', '-C', str(source), '-c', 'credential.helper=', 'fetch', '--depth=1', 'origin', driver.UPSTREAM],
        ['git', '-C', str(source), '-c', 'credential.helper=', 'checkout', '--detach', driver.UPSTREAM],
    ]
    for index, argv in enumerate(commands):
        remaining = 900 - (time.time() - began)
        if remaining <= 0:
            raise ValueError('public_acquisition_deadline')
        driver.bounded_run(argv, root, root, 'source-' + str(index), memory, remaining,
                           network_policy=FETCH_POLICY, disk_root=root, disk_limit=8 * GIB, file_limit=512 * 1024 ** 2)
    audit = audit_source(source)
    # Audit each nested transport BEFORE its first network use; no SSH/auth fallback.
    pending, visited = [source], set()
    while pending:
        item = pending.pop()
        if item in visited:
            continue
        visited.add(item)
        if len(visited) > 256 or len(item.relative_to(source).parts) > 16:
            raise ValueError('public_submodule_scope_budget')
        modules = item / '.gitmodules'
        if not modules.exists():
            continue
        urls = driver.command(['git', 'config', '--file', '.gitmodules', '--get-regexp', r'^submodule\..*\.url$'], cwd=item)
        if any(not row.split(None, 1)[1].startswith('https://github.com/') for row in urls.splitlines()):
            raise ValueError('unreviewed_nested_submodule_transport')
        remaining = 900 - (time.time() - began)
        if remaining <= 0:
            raise ValueError('public_acquisition_deadline')
        driver.bounded_run(['git', '-c', 'credential.helper=', 'submodule', 'update', '--init', '--jobs', '2'],
            item, root, 'public-submodules-' + str(len(visited)), memory, remaining, network_policy=FETCH_POLICY, disk_root=root, disk_limit=8 * GIB, file_limit=512 * 1024 ** 2)
        paths = driver.command(['git', 'config', '--file', '.gitmodules', '--get-regexp', r'^submodule\..*\.path$'], cwd=item)
        for row in paths.splitlines():
            child = (item / row.split(None, 1)[1]).resolve()
            if source not in child.parents:
                raise ValueError('public_submodule_path_escape')
            pending.append(child)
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
    work = root / 'sim'
    manifest = driver.prepare(source, work, observed, version)
    (work / 'execution-start.json').write_text(json.dumps({'at': began}) + '\n')
    policy = work / 'public-downloader.conf'
    policy.write_text(downloader_policy())
    fetch = [str(bazel), '--nosystem_rc', '--nohome_rc', '--batch',
        '--output_user_root=' + str(work / 'bazel-user'), 'fetch', '--lockfile_mode=error',
        '--override_module=build_configuration=' + str(work / 'configuration'),
        '--repository_cache=' + str(work / 'repository-cache'), '--downloader_config=' + str(policy),
        '--', driver.PRIMITIVE, '//submodules/InstantPageUI:Issue89IPCProbe']
    driver.conserve_source(manifest)
    driver.bounded_run(fetch, source, work, 'public-closure', memory,
        max(1, 900 - (time.time() - began)), network_policy=FETCH_POLICY, cache_limit=3 * GIB, disk_root=root, disk_limit=8 * GIB, file_limit=512 * 1024 ** 2)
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
