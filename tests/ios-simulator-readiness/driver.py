"""Disposable, unsigned simulator characterization; no download or CI dispatch code.

No production Make.py/signing route is changed. All runner execution is separately
reviewed; this source entrypoint does not grant API/account/provider access.
"""
from __future__ import annotations

import argparse
import contextlib
import errno
import hashlib
import importlib.util
import json
import os
import platform
import re
import selectors
import signal
import stat
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

UPSTREAM = '4334a025cfdfcbf10ed5d98d5f07914797e7c19f'
BAZEL_SHA = 'dd466352a3e4d3581b8898740ee1ff208866ccbe25f8d367c5dcb950219587e6'
BAZEL_URL = 'https://github.com/bazelbuild/bazel/releases/download/9.2.0/bazel-9.2.0-darwin-arm64'
BUILD_SHA = 'd08e73829d3b3a817607c77a6ba12bad6f1abddb2974cd16c15944f033b34c18'
CORE_FIXTURE_SHA = '4c42be7f1406deb77bf2453d7412e58b4b022292abe682683da37c77299b1993'
FIXTURE_SHA = '75b318233a63c8007758c148f283ed088c786bce8403c9a401340aef8213c94a'
SYNC = ['//submodules/TelegramCore:TelegramCoreTests',
        '//submodules/TelegramCore:TelegramCoreTestsLeanSyncCore',
        '//submodules/TelegramCore/SyncCore/...', '//third-party/lean-runtime/...']
PRIMITIVE = '//submodules/InstantPageUI:Issue89CharacterizationTests'
DENY = '(version 1) (allow default) (deny network*)'
HERE = Path(__file__).resolve().parent


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def command(argv, *, cwd=None, timeout=30):
    # No resolved credentials/owner profile/modified HOME are forwarded.
    env = {key: os.environ[key] for key in ('HOME', 'PATH', 'LANG', 'DEVELOPER_DIR', 'TMPDIR')
           if key in os.environ}
    env.update(GIT_TERMINAL_PROMPT='0', GIT_CONFIG_GLOBAL='/dev/null', GIT_CONFIG_SYSTEM='/dev/null')
    return subprocess.run(argv, cwd=cwd, env=env, text=True, capture_output=True, timeout=timeout, check=True).stdout


def source_resources(source):
    root = Path(source)
    paths = ['Telegram/Telegram-iOS/en.lproj/Localizable.strings',
             'build-system/GenerateStrings/GenerateStrings.py',
             'submodules/TelegramUI/BUILD', 'Tests/ComposerHarness/BUILD']
    result = {}
    for path in paths:
        item = root / path
        if not item.is_file() or item.stat().st_size == 0:
            raise ValueError('real_resource_input_missing')
        if item.read_bytes().startswith(b'version https://git-lfs.github.com/spec/'):
            raise ValueError('resource_is_unresolved_lfs_pointer')
        result[path] = {'sha256': digest(item), 'bytes': item.stat().st_size}
    return result


def inspect(bazel, source):
    if platform.system() != 'Darwin' or platform.machine() != 'arm64':
        raise ValueError('actual_apple_arm64_required')
    path = Path(bazel).resolve(strict=True)
    if digest(path) != BAZEL_SHA:
        raise ValueError('pinned_bazel_missing_no_automatic_download')
    version = command([str(path), '--ignore_all_rc_files', '--batch', 'version', '--gnu_format'])
    if 'bazel 9.2.0' not in version:
        raise ValueError('pinned_bazel_version_required')
    xcode = command(['/usr/bin/xcodebuild', '-version'])
    if not xcode.startswith('Xcode 27.1\n'):
        raise ValueError('pinned_xcode_required')
    runtime = json.loads(command(['/usr/bin/xcrun', 'simctl', 'list', 'runtimes', '--json']))
    devices = json.loads(command(['/usr/bin/xcrun', 'simctl', 'list', 'devicetypes', '--json']))
    sdk = command(['/usr/bin/xcrun', '--sdk', 'iphonesimulator', '--show-sdk-path']).strip()
    return {'at': time.time(), 'platform': 'Darwin-arm64', 'bazel': str(path), 'bazel_sha256': digest(path),
            'xcode': xcode, 'sdk': sdk,
            'sdk_version': command(['/usr/bin/xcrun', '--sdk', 'iphonesimulator', '--show-sdk-version']).strip(),
            'resources': source_resources(source), 'runtimes': runtime['runtimes'], 'device_types': devices['devicetypes'],
            'memory_bytes': int(command(['/usr/sbin/sysctl', '-n', 'hw.memsize']).strip()),
            'execution_accepted': False, 'ipc_egress_analysis_test_acceptance': 'not_yet_run'}


def select_runtime(report, version):
    if version != '26.5' and not re.fullmatch(r'27\.\d+(?:\.\d+)?', version):
        raise ValueError('only_pinned_or_explicit_27_characterization')
    matches = [r for r in report['runtimes'] if r.get('isAvailable') is True and r.get('version') == version
               and r.get('identifier', '').startswith('com.apple.CoreSimulator.SimRuntime.iOS-')]
    if len(matches) != 1 or not any(d.get('name') == 'iPhone 17' for d in report['device_types']):
        raise ValueError('actual_installed_runtime_and_device_required_no_install')
    return {'version': version, 'identifier': matches[0]['identifier'], 'device': 'iPhone 17',
            'acceptance': 'pinned_simulator' if version == '26.5' else '27.x_characterization_only',
            'intended_device_accepted': False}


def configuration(bazel):
    # Unsigned simulator build constants, not a profile/account/API permission.
    # 0/empty are explicitly ABSENT credentials, never advertised as enrollment.
    # The real BuildConfig library still compiles unchanged; no Swift/C stubs.
    return {
        'telegram_bazel_path': str(bazel), 'telegram_use_xcode_managed_codesigning': False,
        'telegram_bundle_id': 'org.telegram.offline.characterization', 'telegram_api_id': '0',
        'telegram_api_hash': '', 'telegram_team_id': '', 'telegram_is_internal_build': '0',
        'telegram_is_appstore_build': '0', 'telegram_appstore_id': '0',
        'telegram_app_specific_url_scheme': 'offline-characterization', 'telegram_premium_iap_product_id': '',
        'telegram_aps_environment': '', 'telegram_enable_siri': False, 'telegram_enable_icloud': False,
        'telegram_enable_watch': True, 'telegram_has_widget_runtime_extension': False,
    }


def tracked_snapshot(source):
    """All original tracked bytes/modes, including initialized submodule content."""
    source = Path(source)
    files = {}
    entries = command(['git', 'ls-files', '--stage', '-z'], cwd=source).split('\0')
    for entry in entries:
        if not entry:
            continue
        metadata, path = entry.split('\t', 1)
        mode, oid, stage = metadata.split()
        if stage != '0':
            raise ValueError('unmerged_source_index')
        item = source / path
        if mode == '160000':
            initialized = (item / '.git').exists()
            files[path] = {'gitlink': oid, 'initialized': initialized}
            if initialized:
                if command(['git', 'rev-parse', 'HEAD'], cwd=item).strip() != oid:
                    raise ValueError('submodule_head_drift')
                files[path]['tracked'] = tracked_snapshot(item)
        elif item.is_symlink():
            files[path] = {'kind': 'symlink', 'target': os.readlink(item), 'oid': oid}
        else:
            files[path] = {'kind': 'file', 'sha256': digest(item),
                           'executable': bool(item.stat().st_mode & stat.S_IXUSR), 'oid': oid}
    return files


def mutation_roster(source):
    value = command(['git', 'status', '--porcelain', '-z', '--untracked-files=all'], cwd=source)
    rows = [row for row in value.split('\0') if row]
    if any(row[:2] not in (' M', '??') for row in rows):
        raise ValueError('foreign_index_or_source_mutation')
    return {row[3:] for row in rows}


def conserve_source(manifest, *, restored=False):
    source = Path(manifest['source'])
    if command(['git', 'rev-parse', 'HEAD'], cwd=source).strip() != UPSTREAM:
        raise ValueError('source_head_changed_preserve_foreign_bytes')
    original = manifest['original_tracked_source']
    expected = json.loads(json.dumps(original))
    if not restored:
        expected['submodules/InstantPageUI/BUILD']['sha256'] = manifest['installed_build_sha256']
    if tracked_snapshot(source) != expected:
        raise ValueError('original_tracked_source_drift_preserve_foreign_bytes')
    allowed = set() if restored else {
        'submodules/InstantPageUI/BUILD',
        'submodules/InstantPageUI/Tests/LinkedDiscussionRichParagraphLayoutTests.swift',
        'submodules/InstantPageUI/Issue89Readiness/IPCProbe.swift',
        'submodules/TelegramCore/Tests/StateSync/LinkedDiscussionRichHistoryTests.swift',
    }
    if mutation_roster(source) != allowed:
        raise ValueError('source_mutation_roster_changed_preserve_foreign_bytes')
    # Ignored Bazel output trees are not original tracked source. They are never
    # reset/cleaned here; original files/index/submodule snapshots remain exact.
    return {'pinned_head_verified': True, 'all_original_tracked_source_verified': True,
            'exact_mutation_roster_verified': True, 'ignored_outputs_not_read_or_reset': True}


def prepare(source, workspace, report, version):
    source, workspace = Path(source).resolve(), Path(workspace).resolve()
    if workspace == source or workspace in source.parents or source in workspace.parents:
        raise ValueError('separate_disposable_workspace_required')
    if command(['git', 'rev-parse', 'HEAD'], cwd=source).strip() != UPSTREAM:
        raise ValueError('wrong_source_revision')
    if command(['git', 'status', '--porcelain'], cwd=source):
        raise ValueError('source_not_clean')
    build = source / 'submodules/InstantPageUI/BUILD'
    fixture = source / 'submodules/InstantPageUI/Tests/LinkedDiscussionRichParagraphLayoutTests.swift'
    if digest(build) != BUILD_SHA or fixture.exists() or digest(HERE / fixture.name) != FIXTURE_SHA:
        raise ValueError('source_or_fixture_drift')
    selected = select_runtime(report, version)
    original_tracked = tracked_snapshot(source)
    core = source / 'submodules/TelegramCore/Tests/StateSync/LinkedDiscussionRichHistoryTests.swift'
    if core.exists() or digest(HERE.parent / 'ios-linked-discussion' / core.name) != CORE_FIXTURE_SHA:
        raise ValueError('core_fixture_drift_or_existing_copy')
    if (source / 'submodules/InstantPageUI/Issue89Readiness').exists():
        raise ValueError('test_probe_path_already_exists')
    workspace.mkdir(parents=True, exist_ok=False)
    repo = workspace / 'configuration'
    repo.mkdir()
    (repo / 'MODULE.bazel').write_text('module(name = "build_configuration")\n')
    (repo / 'BUILD').write_text('exports_files(["variables.bzl"])\n')
    (repo / 'provisioning').mkdir()
    (repo / 'provisioning/BUILD').write_text('exports_files([])\n')
    values = configuration(report['bazel'])
    (repo / 'variables.bzl').write_text(''.join(f'{key} = {value!r}\n' for key, value in values.items()))
    # Preserve every upstream target, including its intended 26.5 runner. This
    # additive test-only alias selects only the actually observed explicit runtime.
    alias = f'''
# disposable characterization only; original runner and production target unchanged
ios_test_runner(
    name = "Issue89CharacterizationRunner",
    device_type = "iPhone 17",
    os_version = "{version}",
)
ios_unit_test(
    name = "Issue89CharacterizationTests",
    minimum_os_version = "15.0",
    runner = ":Issue89CharacterizationRunner",
    resources = ["//submodules/TelegramUI:MathFontResources"],
    deps = [":InstantPageUITestsLib"],
)
'''
    alias += '''
swift_library(
    name = "Issue89IPCProbeLib",
    testonly = True,
    srcs = ["Issue89Readiness/IPCProbe.swift"],
)
ios_unit_test(
    name = "Issue89IPCProbe",
    minimum_os_version = "15.0",
    runner = ":Issue89CharacterizationRunner",
    deps = [":Issue89IPCProbeLib"],
)
'''
    original = build.read_bytes()
    (workspace / 'original.BUILD').write_bytes(original)
    (workspace / 'alias.bzl.txt').write_text(alias)
    build.write_bytes(original + alias.encode())
    fixture.write_bytes((HERE / fixture.name).read_bytes())
    probe = source / 'submodules/InstantPageUI/Issue89Readiness/IPCProbe.swift'
    probe.parent.mkdir(exist_ok=False)
    probe.write_bytes((HERE / 'IPCProbe.swift').read_bytes())
    core.parent.mkdir(parents=True, exist_ok=True)
    core.write_bytes((HERE.parent / 'ios-linked-discussion' / core.name).read_bytes())
    manifest = {'source': str(source), 'workspace': str(workspace), 'source_revision': UPSTREAM,
                'original_build_sha256': BUILD_SHA, 'original_tracked_source': original_tracked, 'installed_build_sha256': digest(build),
                'fixture_sha256': FIXTURE_SHA, 'core_fixture_sha256': CORE_FIXTURE_SHA,
                'ipc_probe_sha256': digest(HERE / 'IPCProbe.swift'), 'runtime': selected, 'report': report,
                'credentials_enrolled': False, 'profile_created': False,
                'lean_stream_required': report.get('lean_stream_required', False),
                'configuration_sha256': digest(repo / 'variables.bzl'), 'execution_accepted': False}
    if manifest['lean_stream_required']:
        manifest['lean_helper_sha256'] = digest(HERE / 'lean_stream.py')
    (workspace / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    return manifest


def lean_override(manifest):
    required = manifest.get('lean_stream_required', False)
    if type(required) is not bool:
        raise ValueError('lean_required_flag_invalid')
    if required != manifest['report'].get('lean_stream_required', False):
        raise ValueError('lean_required_flag_changed')
    if not required:
        if 'lean_toolchain' in manifest: raise ValueError('unenrolled_lean_binding')
        return []
    if manifest.get('lean_helper_sha256') != digest(HERE / 'lean_stream.py'):
        raise ValueError('lean_helper_source_changed')
    binding = manifest.get('lean_toolchain')
    if (type(binding) is not dict or type(manifest.get('workspace')) is not str
            or binding.get('path') != str((Path(manifest['workspace']) / 'verified-lean').resolve())):
        raise ValueError('lean_binding_outside_workspace')
    return lean_helper().verify_binding(binding)


def lean_helper():
    spec = importlib.util.spec_from_file_location('verified_lean_harness', HERE / 'lean_stream.py')
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    return helper


def bazel_command(manifest, phase):
    workspace = Path(manifest['workspace'])
    start = [manifest['report']['bazel'], '--nosystem_rc', '--nohome_rc', '--batch', '--output_user_root=' + str(workspace / 'bazel-user')]
    common = lean_override(manifest) + ['--override_module=build_configuration=' + str(workspace / 'configuration'),
              '--repository_cache=' + str(workspace / 'repository-cache'), '--nofetch', '--lockfile_mode=error',
              '--jobs=2', '--local_test_jobs=2', '--features=swift.use_global_module_cache',
              '-c', 'dbg', '--ios_multi_cpus=sim_arm64', '--watchos_cpus=arm64_32',
              '--@build_bazel_rules_swift//swift:copt=-j', '--@build_bazel_rules_swift//swift:copt=2',
              '--//Telegram:disableProvisioningProfiles', '--define=buildNumber=10000']
    if phase == 'analysis':
        return start + ['build', '--nobuild'] + common + ['--', PRIMITIVE, '//submodules/InstantPageUI:Issue89IPCProbe']
    flags = ['--cache_test_results=no', '--test_output=errors', '--build_tests_only', '--keep_going']
    if phase == 'ipc':
        return start + ['test'] + flags + common + ['--', '//submodules/InstantPageUI:Issue89IPCProbe']
    if phase == 'fullsync':
        return start + ['test'] + flags + common + ['--', *SYNC]
    if phase == 'primitive':
        return start + ['test'] + flags + common + [
            '--test_filter=LinkedDiscussionRichParagraphLayoutTests', '--', PRIMITIVE]
    raise ValueError('unknown_phase')


def rollback(workspace):
    workspace = Path(workspace)
    m = json.loads((workspace / 'manifest.json').read_text())
    source = Path(m['source'])
    conserve_source(m)
    build = source / 'submodules/InstantPageUI/BUILD'
    fixture = source / 'submodules/InstantPageUI/Tests/LinkedDiscussionRichParagraphLayoutTests.swift'
    probe = source / 'submodules/InstantPageUI/Issue89Readiness/IPCProbe.swift'
    core = source / 'submodules/TelegramCore/Tests/StateSync/LinkedDiscussionRichHistoryTests.swift'
    if (digest(core) != CORE_FIXTURE_SHA or digest(build) != m['installed_build_sha256'] or digest(fixture) != FIXTURE_SHA
            or digest(probe) != digest(HERE / 'IPCProbe.swift')):
        raise ValueError('rollback_drift_preserve_unknown')
    original = (workspace / 'original.BUILD').read_bytes()
    if hashlib.sha256(original).hexdigest() != BUILD_SHA:
        raise ValueError('rollback_preimage_corrupt')
    build.write_bytes(original)
    fixture.unlink()
    probe.unlink()
    probe.parent.rmdir()
    core.unlink()
    proof = conserve_source(m, restored=True)
    return {'rollback': 'exact_four_test_paths', 'production_changed': False, 'conservation': proof}


class ObservationUnavailable(ValueError):
    """Fixed vocabulary only: never retain exception text/argv/paths/output."""
    def __init__(self, stage, error=None, *, code='unavailable', command_id=None, outputs=None):
        if stage not in {'ps_capture', 'ps_parse', 'statvfs', 'du_capture', 'du_parse',
                         'cache_prepare', 'cache_scan', 'cache_stat', 'disk_root', 'disk_walk', 'disk_stat'}:
            raise ValueError('unknown_resource_stage')
        if code not in {'unavailable', 'timeout', 'output_bound', 'missing_entry', 'permission_denied',
                        'not_permitted', 'io_error', 'no_space', 'command_failed', 'root_not_observed',
                        'invalid_data', 'observation_bound', 'unsupported_type', 'root_changed', 'cross_device',
                        'permission_changed', 'ambiguous_absence', 'volatility_bound'}:
            raise ValueError('unknown_resource_failure_code')
        classes = {'OSError', 'FileNotFoundError', 'PermissionError', 'ValueError',
                   'UnicodeDecodeError', 'TimeoutExpired', 'CalledProcessError', 'FileExistsError',
                   'NotADirectoryError', 'IsADirectoryError', 'ProcessLookupError', 'InterruptedError',
                   'BrokenPipeError', 'ChildProcessError', 'TimeoutError'}
        self.detail = {'version': 1, 'stage': stage, 'code': code,
                       'exception_class': type(error).__name__ if type(error).__name__ in classes else None,
                       'errno': error.errno if isinstance(error, OSError) and type(error.errno) is int else None,
                       'fixed_command': command_id,
                       'command_exit': error.returncode if isinstance(error, subprocess.CalledProcessError) else None}
        if outputs is not None: self.detail['capture'] = outputs
        super().__init__('resource_observation_unavailable ' + json.dumps(self.detail, sort_keys=True))


def resource_command(command_id, root=None):
    """Only fixed ps/du. Bounded pipes, deadline, no arbitrary diagnostic strings."""
    if command_id == 'ps': argv, limit = ['/bin/ps', '-axo', 'pid=,ppid=,rss=,comm='], 1024 * 1024
    elif command_id == 'du': argv, limit = ['/usr/bin/du', '-sk', str(root)], 16384
    else: raise ValueError('unknown_resource_command')
    env = {k: os.environ[k] for k in ('HOME', 'PATH', 'LANG') if k in os.environ}
    env.update(LANG='C', LC_ALL='C')
    buffers = {'stdout': bytearray(), 'stderr': bytearray()}
    counts = {'stdout': 0, 'stderr': 0}
    limits = {'stdout': limit, 'stderr': 4096}
    child, selector = None, selectors.DefaultSelector()
    stage = command_id + '_capture'
    try:
        child = subprocess.Popen(argv, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        for name in buffers: selector.register(getattr(child, name), selectors.EVENT_READ, name)
        end = time.monotonic() + 30
        while selector.get_map():
            if time.monotonic() >= end:
                raise ObservationUnavailable(stage, subprocess.TimeoutExpired(command_id, 30), code='timeout', command_id=command_id, outputs=counts.copy())
            for key, _ in selector.select(timeout=0.1):
                chunk = os.read(key.fileobj.fileno(), 65536)
                if not chunk:
                    selector.unregister(key.fileobj); continue
                name = key.data; counts[name] += len(chunk)
                if counts[name] > limits[name]:
                    raise ObservationUnavailable(stage, code='output_bound', command_id=command_id, outputs=counts.copy())
                buffers[name].extend(chunk)
        code = child.wait(timeout=max(0.001, end - time.monotonic()))
        if code:
            # Classify only fixed English diagnostics under LANG=C; no message leaks.
            text = bytes(buffers['stderr']).lower()
            reason = next((name for phrase, name in [(b'no such file', 'missing_entry'),
                (b'permission denied', 'permission_denied'), (b'operation not permitted', 'not_permitted'),
                (b'input/output error', 'io_error'), (b'no space left', 'no_space')]
                if phrase in text), 'command_failed')
            raise ObservationUnavailable(stage, subprocess.CalledProcessError(code, command_id), code=reason, command_id=command_id, outputs=counts.copy())
        return bytes(buffers['stdout']).decode('utf-8', errors='strict')
    except ObservationUnavailable: raise
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise ObservationUnavailable(stage, error, command_id=command_id, outputs=counts.copy()) from None
    finally:
        selector.close()
        if child is not None:
            if child.poll() is None: child.kill()  # only this owned fixed ps/du child
            child.wait(timeout=5)
            child.stdout.close(); child.stderr.close()


def process_usage(root_pid, known):
    rows = resource_command('ps').splitlines()
    processes = {}
    try:
        for row in rows:
            if not row.strip(): continue
            fields = row.split(None, 3)
            if len(fields) != 4: raise ValueError('invalid_ps_row')
            pid, parent, rss = map(int, fields[:3])
            if pid < 0 or parent < 0 or rss < 0 or pid in processes: raise ValueError('invalid_ps_value')
            processes[pid] = (parent, rss, fields[3])
        if root_pid not in processes:
            raise ObservationUnavailable('ps_parse', code='root_not_observed', command_id='ps')
    except ValueError as error:
        if isinstance(error, ObservationUnavailable): raise
        raise ObservationUnavailable('ps_parse', error, code='invalid_data', command_id='ps') from None
    known.add(root_pid)
    while True:
        children = {pid for pid, (parent, _, _) in processes.items() if parent in known}
        if children <= known: break
        known.update(children)
    # Missing exited descendants aren't stale RSS; count only current ps rows.
    # Missing root is unknown, never a successful zero observation.
    helpers = {pid for pid, (_, _, name) in processes.items() if any(word in name for word in
               ('CoreSimulator', 'simdiskimaged', 'testmanagerd', 'xctest', 'Simulator.app'))}
    return sum(processes[pid][1] * 1024 for pid in (known | helpers) & processes.keys())


class _DiskChurn(Exception):
    def __init__(self, kind, origin='unspecified'):
        if origin not in {'unspecified', 'entry_absence', 'entry_replacement',
                          'parent_binding', 'inode_generation'}:
            raise ValueError('unknown_disk_churn_origin')
        self.kind, self.origin = kind, origin


class ScopedDiskSampler:
    """Fresh allocated-block samples of one pinned own root, not atomic quotas."""
    MAX_ENTRIES, MAX_DEPTH = 1000000, 64

    def __init__(self, root):
        self.root, self.fd, self.last = Path(root).absolute(), None, None
        self.flags = os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0) | getattr(os, 'O_NOFOLLOW', 0)
        if not (hasattr(os, 'O_DIRECTORY') and hasattr(os, 'O_NOFOLLOW')
                and os.scandir in os.supports_fd and os.stat in os.supports_dir_fd
                and os.open in os.supports_dir_fd):
            raise ObservationUnavailable('disk_root', code='unsupported_type')
        try:
            self.fd = os.open(self.root, self.flags)
            value = os.fstat(self.fd)
            self.pin = self.identity(value)
            if not stat.S_ISDIR(value.st_mode) or value.st_uid != os.geteuid():
                raise ObservationUnavailable('disk_root', code='unsupported_type')
            self.check_root()
        except (OSError, ValueError) as error:
            if self.fd is not None: os.close(self.fd); self.fd = None
            if isinstance(error, ObservationUnavailable): raise
            raise ObservationUnavailable('disk_root', error) from None

    def __enter__(self): return self
    def __exit__(self, *args):
        os.close(self.fd); self.fd = None

    @staticmethod
    def identity(value): return value.st_dev, value.st_ino, stat.S_IFMT(value.st_mode)

    def check_root(self):
        try:
            value, opened = self.root.lstat(), os.fstat(self.fd)
            if self.identity(value) != self.pin or self.identity(opened) != self.pin:
                raise ObservationUnavailable('disk_root', code='root_changed')
            if value.st_uid != os.geteuid() or value.st_mode & 0o500 != 0o500:
                raise ObservationUnavailable('disk_root', code='permission_changed')
        except OSError as error: raise ObservationUnavailable('disk_root', error) from None

    def check_bound(self, depth=0):
        if time.monotonic() >= self.end or self.visited > self.MAX_ENTRIES or depth > self.MAX_DEPTH:
            raise ObservationUnavailable('disk_walk', code='observation_bound')

    def validate(self, value):
        for field in ('st_dev', 'st_ino', 'st_blocks', 'st_size', 'st_ctime_ns'):
            data = getattr(value, field, None)
            if type(data) is not int or data < 0 or (field == 'st_ino' and data == 0):
                raise ObservationUnavailable('disk_stat', code='invalid_data')
        if value.st_dev != self.pin[0]:
            raise ObservationUnavailable('disk_stat', code='cross_device')
        if stat.S_IFMT(value.st_mode) not in (stat.S_IFDIR, stat.S_IFREG, stat.S_IFLNK,
                                              stat.S_IFIFO, stat.S_IFSOCK, stat.S_IFCHR, stat.S_IFBLK):
            raise ObservationUnavailable('disk_stat', code='unsupported_type')
        return value

    def entry(self, parent, name, expected_inode=None):
        self.check_bound()
        try: return self.validate(os.stat(name, dir_fd=parent, follow_symlinks=False))
        except FileNotFoundError as first:
            if first.errno != errno.ENOENT:
                raise ObservationUnavailable('disk_stat', first) from None
            self.check_root()
            try: current = self.validate(os.stat(name, dir_fd=parent, follow_symlinks=False))
            except FileNotFoundError as second:
                if second.errno == errno.ENOENT: raise _DiskChurn('verified_absence', 'entry_absence') from None
                raise ObservationUnavailable('disk_stat', second) from None
            except OSError as error: raise ObservationUnavailable('disk_stat', error) from None
            if expected_inode is not None and current.st_ino != expected_inode:
                raise _DiskChurn('verified_replacement', 'entry_replacement') from None
            # A bare ENOENT followed by the same inode isn't proof of churn.
            raise ObservationUnavailable('disk_stat', first, code='ambiguous_absence') from None
        except OSError as error: raise ObservationUnavailable('disk_stat', error) from None

    @staticmethod
    def signature(value):
        return (value.st_dev, value.st_ino, value.st_mode, value.st_uid,
                value.st_size, value.st_blocks, value.st_mtime_ns, value.st_ctime_ns)

    def account(self, ledger, value, *, blocks=None):
        value = self.validate(value)
        key = value.st_dev, value.st_ino
        record = (value.st_blocks * 512 if blocks is None else blocks,
                  value.st_ctime_ns, stat.S_IFMT(value.st_mode))
        self.merge(ledger, key, record)

    def merge(self, ledger, key, record):
        self.check_bound()
        previous = ledger.get(key)
        if previous is not None:
            # Never mistake inode reuse/changed hardlinks for equal identities.
            if previous[1:] != record[1:]:
                raise _DiskChurn('verified_metadata_change', 'inode_generation')
            if record[2] == stat.S_IFDIR:
                raise ObservationUnavailable('disk_walk', code='unsupported_type')
            record = max(previous[0], record[0]), record[1], record[2]
        ledger[key] = record

    def combine(self, left, right):
        """Consume exclusive same-sample maps; no metadata check is elided.

        Every record was validated in its completed observational visit. Only
        cross-map collisions need merge's generation/directory/max checks. An
        O(1) ownership transfer needs no per-record copy or per-copy clock check.
        Boundaries still fence this operation and each record actually merged.
        """
        self.check_bound()
        if left is right:
            raise ObservationUnavailable('disk_walk', code='invalid_data')
        if len(left) < len(right): left, right = right, left
        for key, record in right.items(): self.merge(left, key, record)
        self.check_bound()
        return left

    def walk_once(self, fd, depth):
        """Complete observational enumeration, not stable namespace membership."""
        before = self.validate(os.fstat(fd))
        ledger = {}
        try:
            with os.scandir(fd) as entries:
                for item in entries:
                    self.visited += 1; self.check_bound(depth)
                    name = item.name
                    if not name or name in ('.', '..') or '/' in name:
                        raise ObservationUnavailable('disk_walk', code='invalid_data')
                    first = self.entry(fd, name, item.inode())
                    child = None
                    try:
                        if stat.S_ISDIR(first.st_mode):
                            try: child = os.open(name, self.flags, dir_fd=fd)
                            except OSError as error:
                                if error.errno in (errno.ENOENT, errno.ELOOP, errno.ENOTDIR):
                                    current = self.entry(fd, name, first.st_ino)
                                    if self.identity(current) != self.identity(first):
                                        raise _DiskChurn('verified_replacement', 'entry_replacement') from None
                                raise ObservationUnavailable('disk_walk', error) from None
                            if self.identity(os.fstat(child)) != self.identity(first):
                                raise _DiskChurn('verified_replacement', 'parent_binding')
                            child_ledger, child_value = self.walk(child, depth + 1)
                            # Keep this inode alive until its named parent binding
                            # is confirmed. Metadata change of this held inode is
                            # an observation, not evidence of inode reuse.
                            last = self.entry(fd, name, first.st_ino)
                            held = self.validate(os.fstat(child))
                            if (self.identity(last) != self.identity(held)
                                    or self.identity(held) != self.identity(first)):
                                raise _DiskChurn('verified_replacement', 'parent_binding')
                            if (self.signature(child_value) != self.signature(held)
                                    or self.signature(held) != self.signature(last)):
                                self.volatile += 1; self.metadata_observations['child_metadata'] += 1
                            key = held.st_dev, held.st_ino
                            previous = child_ledger[key]
                            child_ledger[key] = (max(previous[0], held.st_blocks * 512, last.st_blocks * 512),
                                                 held.st_ctime_ns, stat.S_IFDIR)
                            ledger = self.combine(ledger, child_ledger)
                        else:
                            last = self.entry(fd, name, first.st_ino)
                            if self.identity(first) != self.identity(last):
                                raise _DiskChurn('verified_replacement', 'entry_replacement')
                            if self.signature(first) != self.signature(last):
                                self.volatile += 1; self.metadata_observations['file_metadata'] += 1
                            self.account(ledger, last, blocks=max(first.st_blocks, last.st_blocks) * 512)
                    finally:
                        if child is not None: os.close(child)
            after = self.validate(os.fstat(fd))
            if self.identity(before) != self.identity(after):
                raise _DiskChurn('verified_replacement', 'parent_binding')
            if self.signature(before) != self.signature(after):
                self.volatile += 1; self.metadata_observations['directory_membership'] += 1
            # Known valid metadata; original sampled policy allows creations
            # after this enumeration to enter the NEXT fresh observation.
            self.account(ledger, after, blocks=max(before.st_blocks, after.st_blocks) * 512)
            return ledger, after
        except OSError as error: raise ObservationUnavailable('disk_walk', error) from None

    def walk(self, fd, depth):
        self.check_bound(depth)
        before = self.validate(os.fstat(fd))
        key = before.st_dev, before.st_ino
        if key in self.active_directories:
            raise ObservationUnavailable('disk_walk', code='unsupported_type')
        self.active_directories.add(key)
        try:
            # Same two-visit local bound. No restart of completed sibling trees.
            for attempt in (1, 2):
                self.directory_visits += 1
                if depth == 0: self.root_passes = attempt
                self.check_root(); self.check_bound(depth)
                try:
                    result = self.walk_once(fd, depth)
                    self.check_root(); self.check_bound(depth)
                    return result
                except _DiskChurn as changed:
                    self.churn[changed.kind] += 1
                    self.churn_origins[changed.origin] += 1
                    self.check_root(); self.check_bound(depth)
                    if attempt == 2 or key in self.retry_used:
                        raise ObservationUnavailable('disk_walk', code='volatility_bound') from None
                    self.retry_used.add(key)
                    self.local_rescans += 1
        finally:
            self.active_directories.remove(key)

    def sample(self):
        began = time.monotonic(); self.end = began + 30
        self.visited, self.volatile = 0, 0
        self.directory_visits, self.local_rescans, self.root_passes = 0, 0, 0
        self.active_directories = set()
        self.retry_used = set()
        self.churn_origins = {k: 0 for k in ('unspecified', 'entry_absence', 'entry_replacement', 'parent_binding', 'inode_generation')}
        self.metadata_observations = {k: 0 for k in ('directory_membership', 'child_metadata', 'file_metadata')}
        self.churn = {'verified_absence': 0, 'verified_replacement': 0, 'verified_metadata_change': 0}
        try:
            self.check_root(); self.check_bound()
            ledger, _ = self.walk(self.fd, 0)
            self.check_root(); self.check_bound()
            total = sum(value[0] for value in ledger.values())
            self.check_bound()
            self.last = {'method': 'pinned_fd_observational_inventory_v4', 'bytes': ((total + 1023) // 1024) * 1024,
                         'ledger_merge_strategy': 'exclusive_small_to_large_same_sample_maps',
                         'passes': self.root_passes, 'entries_visited_total': self.visited,
                         'unique_nodes_in_completed_pass': len(ledger), 'verified_churn': self.churn.copy(),
                         'local_subtree_rescans': self.local_rescans, 'directory_visits': self.directory_visits,
                         'rescan_budget': 'one_verified_churn_rescan_per_directory_identity_per_sample',
                         'ledger_complete': True, 'membership_window': 'complete_observational_enumerations_not_stable_membership',
                         'churn_origins': self.churn_origins.copy(), 'metadata_observations': self.metadata_observations.copy(),
                         'global_instant_or_window_upper_bound': False,
                         'entry_envelope': 'max_before_after_blocks_within_completed_local_visit',
                         'metadata_changes_observed': self.volatile, 'seconds': time.monotonic() - began,
                         'root_identity_checked': True, 'not_atomic_snapshot_or_quota': True,
                         'accounting': 'unique_dev_inode_max_before_after_st_blocks_x512_rounded_to_1024'}
            return self.last
        except ObservationUnavailable as error:
            error.detail['disk_sampling'] = {'entries_visited_total': self.visited, 'verified_churn': self.churn.copy(),
                                             'local_subtree_rescans': self.local_rescans,
                                             'churn_origins': self.churn_origins.copy(),
                                             'metadata_observations': self.metadata_observations.copy(),
                                             'seconds': time.monotonic() - began, 'partial_total_accepted': False}
            raise


def disk_usage(root, sampler=None):
    if sampler is not None: return sampler.sample()['bytes']
    # Legacy fixed-du comparator for controlled source fixtures; not enrolled.
    value = resource_command('du', root)
    try:
        rows = value.splitlines()
        if len(rows) != 1 or len(rows[0].split(None, 1)) != 2: raise ValueError('invalid_du_row')
        count = int(rows[0].split(None, 1)[0])
        if count < 0: raise ValueError('invalid_du_count')
        return count * 1024
    except ValueError as error:
        raise ObservationUnavailable('du_parse', error, code='invalid_data', command_id='du') from None


def volume_usage(workspace):
    try:
        fs = os.statvfs(workspace)
        if type(fs.f_bavail) is not int or type(fs.f_frsize) is not int or fs.f_bavail < 0 or fs.f_frsize <= 0:
            raise ValueError('invalid_statvfs')
        return fs.f_bavail * fs.f_frsize
    except (OSError, ValueError) as error:
        raise ObservationUnavailable('statvfs', error) from None


def cache_usage(root):
    total, seen, pending = 0, 0, [root]
    end = time.monotonic() + 30
    try:
        if not stat.S_ISDIR(root.lstat().st_mode): raise ValueError('invalid_cache_root')
    except (OSError, ValueError) as error:
        raise ObservationUnavailable('cache_scan', error) from None
    while pending:
        try:
            with os.scandir(pending.pop()) as scan:
                for entry in scan:
                    seen += 1
                    if seen > 1000000 or time.monotonic() >= end:
                        raise ObservationUnavailable('cache_scan', code='observation_bound')
                    try: st = entry.stat(follow_symlinks=False)
                    except OSError as error: raise ObservationUnavailable('cache_stat', error) from None
                    if stat.S_ISDIR(st.st_mode): pending.append(Path(entry.path))
                    elif stat.S_ISREG(st.st_mode): total += st.st_size
                    elif not stat.S_ISLNK(st.st_mode):
                        raise ObservationUnavailable('cache_stat', code='unsupported_type')
        except ObservationUnavailable: raise
        except OSError as error: raise ObservationUnavailable('cache_scan', error) from None
    return total


PUBLIC_TAIL_BYTES = 4096
PUBLIC_LOG_LIMIT = 512 * 1024 ** 2


def public_log_diagnostic(stream, *, deadline=None):
    """Read only the already opened child-output descriptor, never a caller path."""
    try:
        before = os.fstat(stream.fileno())
        if (not stat.S_ISREG(before.st_mode) or before.st_uid != os.getuid()
                or before.st_size > PUBLIC_LOG_LIMIT):
            return {'status': 'unavailable', 'reason': 'output_identity_or_size'}
        stream.seek(0)
        sha, count, tail = hashlib.sha256(), 0, b''
        while chunk := stream.read(65536):
            if deadline is not None and time.monotonic() >= deadline:
                return {'status': 'unavailable', 'reason': 'output_read_deadline'}
            count += len(chunk)
            if count > PUBLIC_LOG_LIMIT:
                return {'status': 'unavailable', 'reason': 'output_size_changed'}
            sha.update(chunk)
            tail = (tail + chunk)[-PUBLIC_TAIL_BYTES:]
        after = os.fstat(stream.fileno())
        if ((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns, before.st_uid, before.st_mode)
                != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns, after.st_uid, after.st_mode)
                or count != before.st_size):
            return {'status': 'unavailable', 'reason': 'output_changed'}
        text = tail.decode('utf-8', errors='replace')
        # Enrolled clean public acquisition only; additionally suppress accidental
        # URL credentials/query/fragment and common credential-shaped diagnostics.
        text = re.sub(r'https?://[^\s<>]+', lambda m: re.sub(
            r'(?<=//)[^/@]+@', '[redacted]@', m[0].split('?')[0].split('#')[0]), text)
        text = re.sub(r'(?im)authorization\s*[:=][^\r\n]*', 'Authorization: [redacted]', text)
        text = re.sub(r'(?im)(authorization\s*[:=]\s*|bearer\s+|(?:token|password|client_secret)\s*[:=]\s*)[^\s]+',
                      r'\1[redacted]', text)
        return {'status': 'available', 'bytes': count, 'sha256': sha.hexdigest(),
                'tail_bytes': len(tail), 'tail_cap_bytes': PUBLIC_TAIL_BYTES,
                'truncated': count > len(tail), 'sanitized_tail': text}
    except (OSError, ValueError):
        return {'status': 'unavailable', 'reason': 'output_unreadable'}


def export_public_failure(workspace, name, receipt, outputs):
    value = {'version': 1, 'phase': name, 'exit': receipt['exit'],
             'stop_reason': receipt['stop_reason'], 'outputs': outputs,
             'scope': 'enrolled_clean_public_acquisition_only'}
    payload = json.dumps(value, ensure_ascii=True, sort_keys=True) + '\n'
    try:
        path = workspace / (name + '.failure.json')
        with path.open('w') as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        receipt['failure_diagnostic'] = {'status': 'persisted', 'file': path.name,
                                       'sha256': hashlib.sha256(payload.encode()).hexdigest()}
    except OSError:
        receipt['failure_diagnostic'] = {'status': 'persistence_unavailable'}
    # Single JSON line: child output cannot become a GitHub workflow command.
    print('PUBLIC_ACQUISITION_FAILURE ' + payload.rstrip('\n'), flush=True)


def owned_directory_identity(path):
    value = Path(path).lstat()
    if not stat.S_ISDIR(value.st_mode) or value.st_uid != os.getuid():
        raise ValueError('synthetic_directory_identity')
    return value.st_dev, value.st_ino, value.st_uid


def synthetic_log_diagnostic(stream, deadline):
    value = public_log_diagnostic(stream, deadline=deadline)
    if value['status'] != 'available':
        return value
    lines = []
    for line in value['sanitized_tail'].splitlines():
        # Don't reflect a compiler's echoed command line or environment dump.
        if (re.search(r'\b[A-Z][A-Z_0-9]*\s*=', line)
                or re.match(r'^\s*(?:Command |/\S+\s|(?:clang\S*|swift\S*|bazel|env|xcrun)\s)', line)):
            lines.append('[command-or-environment-line-suppressed]')
        else:
            lines.append(re.sub(r'(?<![:\w])/(?:[^\s<>"\x27]+)', '[local-path]', line))
    value['sanitized_tail'] = '\n'.join(lines) + ('\n' if value['sanitized_tail'].endswith('\n') else '')
    return value


class SyntheticDiagnosticScope:
    """Not a general log-reader API: only execute's exact disposable XCTest graph.

    Enrollment is checked before launch AND before/after descriptor reads. It is
    independent of public-acquisition authority. No arbitrary target/path input.
    """
    def __init__(self, source, workspace, phase):
        if phase not in ('ipc', 'primitive'):
            raise ValueError('unenrolled_synthetic_phase')
        self.source, self.workspace, self.phase = Path(source), Path(workspace), phase
        self.roots = [owned_directory_identity(p) for p in (self.source, self.workspace)]
        self.manifest_sha = digest(self.workspace / 'manifest.json')
        self.harness_sha = digest(HERE / 'driver.py')
        self.previous_xml = xml_identity(xctest_path(self.source, phase))
        self.verify()

    def verify(self):
        if ([owned_directory_identity(p) for p in (self.source, self.workspace)] != self.roots
                or digest(self.workspace / 'manifest.json') != self.manifest_sha
                or digest(HERE / 'driver.py') != self.harness_sha):
            raise ValueError('synthetic_source_identity_changed')
        manifest = json.loads((self.workspace / 'manifest.json').read_text())
        if (manifest.get('credentials_enrolled') is not False or manifest.get('profile_created') is not False
                or manifest.get('source_revision') != UPSTREAM
                or manifest.get('source') != str(self.source) or manifest.get('workspace') != str(self.workspace)):
            raise ValueError('synthetic_no_account_binding_required')
        expected = ''.join(f'{key} = {value!r}\n' for key, value in configuration(manifest['report']['bazel']).items())
        if (self.workspace / 'configuration/variables.bzl').read_text() != expected:
            raise ValueError('synthetic_configuration_changed')
        for path, sha in [
            ('submodules/InstantPageUI/BUILD', manifest['installed_build_sha256']),
            ('submodules/InstantPageUI/Issue89Readiness/IPCProbe.swift', digest(HERE / 'IPCProbe.swift')),
            ('submodules/InstantPageUI/Tests/LinkedDiscussionRichParagraphLayoutTests.swift', FIXTURE_SHA),
            ('submodules/TelegramCore/Tests/StateSync/LinkedDiscussionRichHistoryTests.swift', CORE_FIXTURE_SHA),
        ]:
            if digest(self.source / path) != sha:
                raise ValueError('synthetic_fixture_changed')
        conserve_source(manifest)
        lean_override(manifest)
        return manifest

    def validate_launch(self, argv, source, workspace, phase, network_policy, file_limit):
        manifest = self.verify()
        if (source != self.source or workspace != self.workspace or phase != self.phase
                or argv != bazel_command(manifest, phase) or network_policy != DENY
                or file_limit != PUBLIC_LOG_LIMIT):
            raise ValueError('synthetic_launch_not_enrolled')


def synthetic_xml_diagnostic(scope):
    """Fixed target only, no XML text/attributes/paths exported. Never acceptance.

    Bazel's testlogs alias is legitimate only when its resolved target stays
    under this owned workspace's bazel-user. Open resolved components with
    nofollow directory FDs; no arbitrary caller path or owner file fallback.
    """
    target = 'Issue89IPCProbe' if scope.phase == 'ipc' else 'Issue89CharacterizationTests'
    result = {'target': target, 'accepted': False}
    try:
        root = scope.workspace.resolve(strict=True)
        path = xctest_path(scope.source, scope.phase).resolve(strict=True)
        relative = path.relative_to(root)
        if (len(relative.parts) > 64 or relative.parts[0] != 'bazel-user'
                or relative.parts[-4:] != ('submodules', 'InstantPageUI', target, 'test.xml')):
            raise ValueError('xml_outside_owned_bazel_root')
        with contextlib.ExitStack() as stack:
            fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            stack.callback(os.close, fd)
            if (os.fstat(fd).st_dev, os.fstat(fd).st_ino, os.fstat(fd).st_uid) != scope.roots[1]:
                raise ValueError('xml_root_changed')
            for part in relative.parts[:-1]:
                fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                stack.callback(os.close, fd)
                if os.fstat(fd).st_uid != os.getuid():
                    raise ValueError('xml_foreign_directory')
            fd = os.open(relative.parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            stack.callback(os.close, fd)
            before = os.fstat(fd)
            if (not stat.S_ISREG(before.st_mode) or before.st_uid != os.getuid()
                    or not 0 < before.st_size <= 1024 ** 2):
                raise ValueError('xml_identity_or_size')
            data = os.read(fd, 1024 ** 2 + 1)
            after = os.fstat(fd)
            if ((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns)
                    != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)
                    or len(data) != before.st_size):
                raise ValueError('xml_changed')
            if xctest_path(scope.source, scope.phase).resolve(strict=True) != path:
                raise ValueError('xml_alias_changed')
        result.update(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
        data.decode('utf-8', errors='strict')
        if b'\x00' in data or b'<!DOCTYPE' in data.upper() or b'<!ENTITY' in data.upper():
            raise ValueError('xml_declaration_forbidden')
        tree = ET.fromstring(data)
        cases = list(tree.iter('testcase'))
        if len(cases) > 1000:
            raise ValueError('xml_cardinality')
        result.update(status='parsed_diagnostic_only', cases=len(cases),
                      failures=sum(1 for c in cases if c.find('failure') is not None),
                      errors=sum(1 for c in cases if c.find('error') is not None),
                      skipped=sum(1 for c in cases if c.find('skipped') is not None),
                      fresh=xml_identity(xctest_path(scope.source, scope.phase)) != scope.previous_xml)
        expected = (['testRealSimulatorXCTestExecutes'] if scope.phase == 'ipc' else re.findall(
            r'func (test\w+)\(', (HERE / 'LinkedDiscussionRichParagraphLayoutTests.swift').read_text()))
        result['expected_methods_present'] = all(any(name in c.get('name', '') for c in cases) for name in expected)
    except FileNotFoundError:
        result.update(status='unavailable', reason='xml_missing')
    except (OSError, ValueError, RuntimeError, ET.ParseError):
        result.update(status='unavailable', reason='xml_unreadable_or_invalid')
    return result


def export_synthetic_failure(scope, receipt, outputs, xml):
    value = {'version': 1, 'scope': 'enrolled_offline_no_account_xctest_only',
             'phase': scope.phase, 'manifest_sha256': scope.manifest_sha,
             'harness_sha256': scope.harness_sha, 'exit': receipt['exit'],
             'stop_reason': receipt['stop_reason'], 'outputs': outputs, 'xml': xml,
             'acceptance': False}
    payload = json.dumps(value, ensure_ascii=True, sort_keys=True) + '\n'
    # No exception/body/path reflected if persistence is unavailable.
    try:
        path = scope.workspace / (scope.phase + '.synthetic-failure-' + str(time.time_ns()) + '.json')
        root_fd = os.open(scope.workspace, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            st = os.fstat(root_fd)
            if (st.st_dev, st.st_ino, st.st_uid) != scope.roots[1]:
                raise ValueError('diagnostic_root_changed')
            fd = os.open(path.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=root_fd)
            with os.fdopen(fd, 'w') as stream:
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode) or os.fstat(stream.fileno()).st_uid != os.getuid():
                    raise ValueError('diagnostic_output_identity')
                stream.write(payload); stream.flush(); os.fsync(stream.fileno())
            os.fsync(root_fd)
        finally:
            os.close(root_fd)
        receipt['synthetic_failure_diagnostic'] = {'status': 'persisted', 'file': path.name,
                                                 'sha256': hashlib.sha256(payload.encode()).hexdigest()}
    except (OSError, ValueError):
        receipt['synthetic_failure_diagnostic'] = {'status': 'persistence_unavailable'}
    print('SYNTHETIC_XCTEST_FAILURE ' + payload.rstrip('\n'), flush=True)


def bounded_run(argv, source, workspace, name, memory_bytes, seconds=3600, *, network_policy=DENY, cache_limit=None, disk_root=None, disk_limit=None, file_limit=None, public_acquisition_diagnostics=False, synthetic_diagnostics=None):
    if public_acquisition_diagnostics and (not re.fullmatch(
            r"source-[0-2]|public-submodules-[1-9][0-9]*|public-closure|public-lean", name)
            or file_limit is None or not 0 < file_limit <= PUBLIC_LOG_LIMIT):
        raise ValueError("unreviewed_public_diagnostic_scope")
    if synthetic_diagnostics is not None:
        if type(synthetic_diagnostics) is not SyntheticDiagnosticScope or public_acquisition_diagnostics:
            raise ValueError('unreviewed_synthetic_diagnostic_scope')
        synthetic_diagnostics.validate_launch(argv, source, workspace, name, network_policy, file_limit)
    synthetic_xml, synthetic_unavailable = None, False
    outputs = None
    known, peak, reason = set(), 0, None
    observation_failure, observation_stage = None, 'ps_capture'
    disk_iteration_completed = False
    persistence_safe = True
    cache_root = workspace / 'repository-cache'
    if cache_limit is not None:
        # A real empty directory before launch; later disappearance is unknown.
        try:
            cache_root.mkdir(exist_ok=True)
            if not stat.S_ISDIR(cache_root.lstat().st_mode):
                raise ObservationUnavailable('cache_prepare', code='unsupported_type')
        except OSError as error: raise ObservationUnavailable('cache_prepare', error) from None
    began = time.monotonic()
    env = {key: os.environ[key] for key in ('HOME', 'PATH', 'LANG', 'DEVELOPER_DIR', 'TMPDIR')
           if key in os.environ}
    env.update(GIT_TERMINAL_PROMPT='0', GIT_CONFIG_GLOBAL='/dev/null', GIT_CONFIG_SYSTEM='/dev/null')
    launch = ['/usr/bin/sandbox-exec', '-p', network_policy, *argv]
    if file_limit is not None:
        launch = [sys.executable, '-c',
            'import os,resource,sys; n=int(sys.argv[1]); resource.setrlimit(resource.RLIMIT_FSIZE,(n,n)); os.execv(sys.argv[2],sys.argv[2:])',
            str(file_limit), *launch]

    disk_context = ScopedDiskSampler(disk_root or workspace) if disk_limit is not None else contextlib.nullcontext(None)
    # Synthetic diagnostics use anonymous owned FDs, never preexisting paths.
    output = (lambda suffix: tempfile.TemporaryFile(mode='w+b', dir=workspace)
              if synthetic_diagnostics is not None else (workspace / (name + suffix)).open('w+b'))
    with disk_context as disk_sampler, output('.stdout') as stdout, output('.stderr') as stderr:
        child = subprocess.Popen(launch, cwd=source, env=env, stdout=stdout, stderr=stderr, start_new_session=True)
        try:
            while child.poll() is None:
                disk_iteration_completed = False
                observation_stage = 'ps_capture'
                peak = max(peak, process_usage(child.pid, known))
                observation_stage = 'statvfs'
                free_bytes = volume_usage(workspace)
                observation_stage = 'disk_walk'
                disk_bytes = disk_usage(disk_root or workspace, disk_sampler) if disk_limit else 0
                disk_iteration_completed = True
                observation_stage = 'cache_scan'
                cached = cache_usage(cache_root) if cache_limit else 0
                if disk_limit is not None and disk_bytes > disk_limit:
                    reason = 'scoped_total_disk_budget_reached'
                elif cache_limit is not None and cached > cache_limit:
                    reason = 'dependency_cache_byte_budget_reached'
                elif peak > memory_bytes:
                    reason = 'measured_family_plus_simulator_helpers_exceeds_budget'
                elif free_bytes < 2 * 1024 ** 3:
                    reason = 'disk_reserve_reached'
                elif time.monotonic() - began > seconds:
                    reason = 'phase_time_limit'
                if reason:
                    break
                time.sleep(0.25)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            reason = 'resource_observation_unavailable'
            observation_failure = (error.detail if isinstance(error, ObservationUnavailable)
                                   else ObservationUnavailable(observation_stage, error).detail)
        finally:
            if child.poll() is None:
                # Only this newly created fixture process group; no host services.
                os.killpg(child.pid, signal.SIGTERM)
                try:
                    child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGKILL)
            code = child.wait()
        if disk_sampler is not None:
            try: disk_sampler.check_root()
            except ObservationUnavailable as error:
                reason, observation_failure = 'resource_observation_unavailable', error.detail
                persistence_safe, disk_iteration_completed = False, False
        disk_observation = ({'latest_completed_sample': disk_sampler.last,
                             'current_iteration_completed': disk_iteration_completed}
                            if disk_sampler is not None and disk_sampler.last is not None else None)
        if public_acquisition_diagnostics and (code != 0 or reason):
            outputs = {'stdout': public_log_diagnostic(stdout),
                       'stderr': public_log_diagnostic(stderr)}
        if synthetic_diagnostics is not None:
            try:
                if not persistence_safe:
                    raise ValueError('root_binding_unavailable')
                synthetic_diagnostics.verify()
                deadline = min(began + seconds, time.monotonic() + 10)
                outputs = {'stdout': synthetic_log_diagnostic(stdout, deadline),
                           'stderr': synthetic_log_diagnostic(stderr, deadline)}
                synthetic_xml = synthetic_xml_diagnostic(synthetic_diagnostics)
                synthetic_diagnostics.verify()
                if (code == 0 and not reason and synthetic_xml.get('status') == 'parsed_diagnostic_only'
                        and synthetic_xml.get('fresh') is True and synthetic_xml['cases'] > 0
                        and synthetic_xml.get('expected_methods_present') is True
                        and not any(synthetic_xml[key] for key in ('failures', 'errors', 'skipped'))):
                    outputs = None
            except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
                outputs, synthetic_xml, synthetic_unavailable = None, None, True
    receipt = {'exit': code, 'stop_reason': reason, 'family_and_helper_rss_peak_bytes': peak,
               'seconds': time.monotonic() - began, 'sampling_is_not_kernel_oom_protection': True,
               'per_file_kernel_limit_bytes': file_limit, 'scoped_disk_limit_bytes': disk_limit,
               'shared_helper_ownership_not_inferred': True}
    if disk_observation is not None:
        receipt['disk_observation'] = disk_observation
    if observation_failure is not None:
        receipt['resource_observation'] = observation_failure
    if synthetic_unavailable:
        receipt['synthetic_failure_diagnostic'] = {'status': 'unavailable', 'reason': 'enrollment_or_source_identity'}
    if persistence_safe:
        if outputs is not None:
            if synthetic_diagnostics is not None:
                export_synthetic_failure(synthetic_diagnostics, receipt, outputs, synthetic_xml)
            else:
                export_public_failure(workspace, name, receipt, outputs)
        (workspace / (name + '.receipt.json')).write_text(json.dumps(receipt, indent=2) + '\n')
    else:
        receipt['persistence'] = 'unavailable_root_binding'
        print('RESOURCE_OBSERVATION_FAILURE ' + json.dumps(receipt, sort_keys=True, ensure_ascii=True), flush=True)
    if code != 0 or reason:
        raise ValueError('bounded_phase_failed_read_exact_receipt_no_retry')
    return receipt


def xctest_results(source, phase):
    if phase not in ('ipc', 'primitive'):
        return {'not_a_selected_xctest_phase': True}
    target = 'Issue89IPCProbe' if phase == 'ipc' else 'Issue89CharacterizationTests'
    expected = ['testRealSimulatorXCTestExecutes'] if phase == 'ipc' else re.findall(
        r'func (test\w+)\(', (HERE / 'LinkedDiscussionRichParagraphLayoutTests.swift').read_text())
    path = Path(source) / 'bazel-testlogs/submodules/InstantPageUI' / target / 'test.xml'
    xml_bytes = path.read_bytes()
    tree = ET.fromstring(xml_bytes)
    cases = list(tree.iter('testcase'))
    if (not cases or any(any(node.tag in ('failure', 'error', 'skipped') for node in case) for case in cases)
            or any(not any(name in case.get('name', '') for case in cases) for name in expected)):
        raise ValueError('actual_expected_xctest_methods_not_verified')
    return {'target': target, 'methods_verified': expected, 'test_xml_sha256': hashlib.sha256(xml_bytes).hexdigest()}


def xctest_path(source, phase):
    if phase not in ('ipc', 'primitive'):
        return None
    target = 'Issue89IPCProbe' if phase == 'ipc' else 'Issue89CharacterizationTests'
    return Path(source) / 'bazel-testlogs/submodules/InstantPageUI' / target / 'test.xml'


def xml_identity(path):
    if path is None or not path.exists():
        return None
    value = path.stat()
    return value.st_dev, value.st_ino, value.st_mtime_ns, value.st_ctime_ns, value.st_size


def require_accepted_phase(workspace, phase, manifest, manifest_sha256):
    """Raw exit-zero diagnostics are never a prerequisite acceptance."""
    try:
        accepted = json.loads((workspace / (phase + '.accepted.json')).read_text())
        raw_path = workspace / (phase + '.receipt.json')
        raw_bytes = raw_path.read_bytes()
        raw = json.loads(raw_bytes)
        if (type(accepted['version']) is not int or accepted['version'] != 1
                or accepted['phase'] != phase or accepted['accepted'] is not True
                or accepted['manifest_sha256'] != manifest_sha256
                or digest(workspace / 'manifest.json') != manifest_sha256
                or accepted['runtime'] != manifest['runtime']
                or accepted['raw_receipt_sha256'] != hashlib.sha256(raw_bytes).hexdigest()
                or type(raw['exit']) is not int or raw['exit'] != 0 or raw['stop_reason'] is not None
                or accepted['actual_tests'] != xctest_results(Path(manifest['source']), phase)):
            raise ValueError('accepted_phase_invalid')
        return accepted
    except (OSError, ValueError, TypeError, KeyError, ET.ParseError):
        raise ValueError('accepted_phase_missing_stale_or_invalid') from None


def save_accepted_phase(workspace, phase, manifest, manifest_sha256, tests, conservation):
    if digest(workspace / 'manifest.json') != manifest_sha256:
        raise ValueError('phase_manifest_changed')
    raw_bytes = (workspace / (phase + '.receipt.json')).read_bytes()
    raw = json.loads(raw_bytes)
    if type(raw['exit']) is not int or raw['exit'] != 0 or raw['stop_reason'] is not None:
        raise ValueError('raw_phase_not_successful')
    accepted = {'version': 1, 'phase': phase, 'accepted': True,
                'manifest_sha256': manifest_sha256, 'runtime': manifest['runtime'],
                'actual_tests': tests, 'conservation_after': conservation,
                'raw_receipt_sha256': hashlib.sha256(raw_bytes).hexdigest()}
    target = workspace / (phase + '.accepted.json')
    pending = workspace / (phase + '.accepted.pending-' + str(time.time_ns()))
    with pending.open('x') as output:
        json.dump(accepted, output, indent=2)
        output.write('\n')
        output.flush()
        os.fsync(output.fileno())
    os.replace(pending, target)
    return accepted


def execute(workspace, phase):
    workspace = Path(workspace).resolve()
    if phase not in ('analysis', 'ipc', 'primitive', 'fullsync'):
        raise ValueError('unknown_phase')
    accepted_path = workspace / (phase + '.accepted.json')
    if accepted_path.exists():
        # Preserve evidence, but invalidate previous success BEFORE any new guard
        # or attempt can fail. Only the canonical accepted filename is trusted.
        os.replace(accepted_path, workspace / (phase + '.accepted.previous-' + str(time.time_ns())))
    manifest_bytes = (workspace / 'manifest.json').read_bytes()
    manifest_sha256 = hashlib.sha256(manifest_bytes).hexdigest()
    manifest = json.loads(manifest_bytes)
    source = Path(manifest['source'])
    lean_override(manifest)  # Mandatory verified binding before any new phase process.
    conservation = conserve_source(manifest)
    if digest(source / 'submodules/InstantPageUI/BUILD') != manifest['installed_build_sha256']:
        raise ValueError('prepared_source_drift')
    if (digest(source / 'submodules/InstantPageUI/Tests/LinkedDiscussionRichParagraphLayoutTests.swift') != FIXTURE_SHA
            or digest(source / 'submodules/InstantPageUI/Issue89Readiness/IPCProbe.swift') != manifest['ipc_probe_sha256']
            or digest(source / 'submodules/TelegramCore/Tests/StateSync/LinkedDiscussionRichHistoryTests.swift') != CORE_FIXTURE_SHA):
        raise ValueError('fixture_drift')
    if digest(workspace / 'configuration/variables.bzl') != manifest['configuration_sha256']:
        raise ValueError('prepared_configuration_drift')
    fresh = inspect(manifest['report']['bazel'], source)
    if select_runtime(fresh, manifest['runtime']['version']) != manifest['runtime']:
        raise ValueError('actual_runtime_changed')
    if phase == 'fullsync':
        # Original sync runners are not the new InstantPageUI alias. Never
        # silently replace required 26.5 coverage with 27.x characterization.
        select_runtime(fresh, '26.5')
    if phase in ('primitive', 'fullsync'):
        require_accepted_phase(workspace, 'ipc', manifest, manifest_sha256)
    # No token, profile, account initialization or API permission is provided.
    # Probe loopback AND external denial independently before any test execution.
    probe = """import errno,socket
for address in [('127.0.0.1',9),('192.0.2.1',443)]:
 try: socket.create_connection(address,timeout=1)
 except OSError as e: assert e.errno in (errno.EPERM,errno.EACCES), 'deny_not_established'
 else: raise AssertionError('network_allowed')
print('independent_loopback_and_egress_denied')
"""
    budget = min(fresh['memory_bytes'], 7 * 1024 ** 3) - 2 * 1024 ** 3
    if budget <= 0:
        raise ValueError('insufficient_host_headroom')
    deny = bounded_run(['/usr/bin/python3', '-c', probe], source, workspace, 'egress', budget, 30)
    started = workspace / 'execution-start.json'
    if not started.exists():
        started.write_text(json.dumps({'at': time.time()}) + '\n')
    remaining = 3600 - (time.time() - json.loads(started.read_text())['at'])
    if remaining <= 0:
        raise ValueError('total_one_hour_budget_exhausted_no_retry')
    previous_xml = xml_identity(xctest_path(source, phase))
    result = bounded_run(bazel_command(manifest, phase), source, workspace, phase, budget, remaining,
                         disk_root=workspace.parent, disk_limit=8 * 1024 ** 3, file_limit=512 * 1024 ** 2,
                         synthetic_diagnostics=(SyntheticDiagnosticScope(source, workspace, phase)
                                                if phase in ('ipc', 'primitive') else None))
    lean_override(manifest)
    actual_tests = xctest_results(source, phase)
    if xctest_path(source, phase) is not None and xml_identity(xctest_path(source, phase)) == previous_xml:
        raise ValueError('actual_xctest_xml_not_refreshed')
    conservation_after = conserve_source(manifest)
    # Only the selected XCTest phases produce an accepted-phase certificate.
    # Analysis/fullsync diagnostics do not imply selected-XCTest/full-suite acceptance.
    accepted = (save_accepted_phase(workspace, phase, manifest, manifest_sha256, actual_tests, conservation_after)
                if phase in ('ipc', 'primitive') else None)
    return {'phase': phase, 'accepted_phase': accepted, 'egress': deny, 'result': result, 'runtime': manifest['runtime'],
            'conservation_after': conservation_after, 'actual_tests': actual_tests,
            'conservation': conservation, 'bubble_or_intended_device_accepted': False, 'model_provider_calls_authorized': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='operation', required=True)
    p = sub.add_parser('inspect'); p.add_argument('--bazel', required=True); p.add_argument('--source', required=True)
    p = sub.add_parser('prepare')
    for arg in ('source', 'workspace', 'report', 'os-version'):
        p.add_argument('--' + arg, required=True)
    p = sub.add_parser('commands'); p.add_argument('--workspace', required=True)
    p = sub.add_parser('execute'); p.add_argument('--workspace', required=True)
    p.add_argument('--phase', choices=['analysis', 'ipc', 'primitive', 'fullsync'], required=True)
    p = sub.add_parser('rollback'); p.add_argument('--workspace', required=True)
    args = parser.parse_args()
    if args.operation == 'inspect':
        result = inspect(args.bazel, args.source)
    elif args.operation == 'prepare':
        result = prepare(args.source, args.workspace, json.loads(Path(args.report).read_text()), args.os_version)
    elif args.operation == 'commands':
        manifest = json.loads((Path(args.workspace) / 'manifest.json').read_text())
        result = {'commands': {phase: bazel_command(manifest, phase) for phase in ('analysis','ipc','primitive','fullsync')},
                  'guard': ['/usr/bin/sandbox-exec', '-p', DENY], 'execution_accepted': False,
                  'required_before_execution': ['actual IPC and independent egress denial',
                      'pre-staged exact dependency closure --nofetch', 'whole-family measurement/resource gate']}
    elif args.operation == 'execute':
        result = execute(args.workspace, args.phase)
    else:
        result = rollback(args.workspace)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
