"""Disposable synthetic/no-account fixtures only; no Apple/network/provider calls."""
import hashlib
import json
import os
import subprocess
import sys
import time

import pytest
from test_driver import driver, fake_tree, report


@pytest.fixture
def scope(tmp_path, monkeypatch):
    source, _ = fake_tree(tmp_path, monkeypatch)
    workspace = tmp_path / 'fixture'
    driver.prepare(source, workspace, report(), '27.1')
    return driver.SyntheticDiagnosticScope(source, workspace, 'ipc')


def xml_file(scope, content=b'<testsuite><testcase name="testRealSimulatorXCTestExecutes"/></testsuite>'):
    path = scope.workspace / 'bazel-user/output/bazel-out/testlogs/submodules/InstantPageUI/Issue89IPCProbe/test.xml'
    path.parent.mkdir(parents=True, exist_ok=True)
    alias = scope.source / 'bazel-testlogs'
    if not alias.exists():
        alias.symlink_to(scope.workspace / 'bazel-user/output/bazel-out/testlogs', target_is_directory=True)
    path.write_bytes(content)
    return path


@pytest.mark.parametrize('bad', ['account', 'profile', 'config', 'production', 'fixture', 'manifest', 'harness'])
def test_drift_rejects_enrollment_preserves_foreign_bytes(scope, monkeypatch, bad):
    if bad in ('account', 'profile', 'manifest'):
        path = scope.workspace / 'manifest.json'
        value = json.loads(path.read_text())
        value[{'account': 'credentials_enrolled', 'profile': 'profile_created', 'manifest': 'foreign'}[bad]] = True
        path.write_text(json.dumps(value))
    elif bad == 'config':
        path = scope.workspace / 'configuration/variables.bzl'
        path.write_text('telegram_api_id = 123')
    elif bad == 'harness':
        original = driver.digest
        monkeypatch.setattr(driver, 'digest', lambda p: 'changed' if str(p).endswith('driver.py') else original(p))
        path = scope.source / 'original-production.swift'
    else:
        path = (scope.source / 'original-production.swift' if bad == 'production' else
                scope.source / 'submodules/InstantPageUI/Issue89Readiness/IPCProbe.swift')
        path.write_text('foreign bytes')
    before = path.read_bytes()
    with pytest.raises(ValueError):
        scope.verify()
    assert path.read_bytes() == before


@pytest.mark.parametrize('phase', ['analysis', 'fullsync', 'source-0', '../ipc'])
def test_non_xctest_scope_never_enrolled(scope, phase):
    with pytest.raises(ValueError, match='unenrolled_synthetic_phase'):
        driver.SyntheticDiagnosticScope(scope.source, scope.workspace, phase)


@pytest.mark.parametrize('change', ['argv', 'network', 'limit', 'phase', 'source'])
def test_exact_launch_required_before_child(scope, change):
    argv = driver.bazel_command(scope.verify(), 'ipc')
    args = [argv, scope.source, scope.workspace, 'ipc', driver.DENY, driver.PUBLIC_LOG_LIMIT]
    if change == 'argv': args[0] = ['arbitrary-command']
    elif change == 'network': args[4] = '(allow network*)'
    elif change == 'limit': args[5] *= 2
    elif change == 'phase': args[3] = 'primitive'
    else: args[1] = scope.workspace
    with pytest.raises(ValueError, match='synthetic_launch_not_enrolled'):
        scope.validate_launch(*args)


@pytest.mark.parametrize('payload,reason', [(b'<broken', 'xml_unreadable_or_invalid'),
    (b'<!DOCTYPE x [<!ENTITY x "secret">]><testsuite/>', 'xml_unreadable_or_invalid'),
    (b'\xff\xfe<\x00', 'xml_unreadable_or_invalid'), (b'x' * (1024**2+1), 'xml_unreadable_or_invalid')],
    ids=['broken-xml', 'entity-xml', 'nonutf8-xml', 'oversize-1mib'])
def test_corrupt_or_unbounded_xml_is_unknown_not_pass(scope, payload, reason):
    xml_file(scope, payload)
    value = driver.synthetic_xml_diagnostic(scope)
    assert value['status'] == 'unavailable' and value['reason'] == reason and value['accepted'] is False


def test_missing_xml_is_unknown_and_fixed_target(scope):
    value = driver.synthetic_xml_diagnostic(scope)
    assert value == {'target': 'Issue89IPCProbe', 'accepted': False, 'status': 'unavailable', 'reason': 'xml_missing'}


def test_xml_counts_only_no_private_names_bodies_or_attributes(scope):
    xml_file(scope, b'<testsuite><testcase name="secret-name"><failure>private-body</failure></testcase><testcase name="x"><skipped/></testcase></testsuite>')
    value = driver.synthetic_xml_diagnostic(scope)
    assert value['cases'] == 2 and value['failures'] == value['skipped'] == 1
    assert value['accepted'] is False
    assert 'private' not in json.dumps(value) and 'secret-name' not in json.dumps(value)


def test_xml_foreign_alias_denied_without_content_export(scope, tmp_path):
    foreign = tmp_path / 'foreign'
    foreign.mkdir()
    (foreign / 'test.xml').write_text('private')
    (scope.source / 'bazel-testlogs').symlink_to(foreign, target_is_directory=True)
    value = driver.synthetic_xml_diagnostic(scope)
    assert value['status'] == 'unavailable' and 'private' not in json.dumps(value)


@pytest.mark.parametrize('size', [0, 4096, 4097, 200000])
def test_owned_fd_full_hash_bounded_tail_and_safe_single_line(scope, capsys, size):
    payload = b'x' * size + b'\n::error::not-command\nAuthorization: Bearer private-token\nhttps://u:p@public.invalid/?token=hidden\npassword=secret'
    with (scope.workspace / 'output').open('w+b') as stream:
        stream.write(payload); stream.flush()
        output = driver.public_log_diagnostic(stream, deadline=time.monotonic()+10)
    assert output['sha256'] == hashlib.sha256(payload).hexdigest()
    assert output['bytes'] == len(payload) and output['tail_bytes'] <= 4096
    driver.export_synthetic_failure(scope, {'exit': 3, 'stop_reason': None}, {'stderr': output}, driver.synthetic_xml_diagnostic(scope))
    text = capsys.readouterr().out
    assert len(text.splitlines()) == 1 and text.startswith('SYNTHETIC_XCTEST_FAILURE {')
    for private in ['private-token', 'u:p', 'hidden', 'password=secret']:
        assert private not in text


def test_changing_fd_deadline_closed_and_identity_failure_are_unknown(scope, monkeypatch):
    path = scope.workspace / 'output'
    with path.open('w+b') as stream:
        stream.write(b'a'*100000); stream.flush()
        class Changing:
            fileno = stream.fileno
            seek = stream.seek
            def read(self, n):
                value = stream.read(n)
                os.utime(path, ns=(1, 1))
                return value
        assert driver.public_log_diagnostic(Changing())['reason'] == 'output_changed'
        assert driver.public_log_diagnostic(stream, deadline=0)['reason'] == 'output_read_deadline'
        real = driver.os.getuid
        monkeypatch.setattr(driver.os, 'getuid', lambda: real()+1)
        assert driver.public_log_diagnostic(stream)['reason'] == 'output_identity_or_size'
    assert driver.public_log_diagnostic(stream)['reason'] == 'output_unreadable'


def test_actual_controlled_child_failure_exports_before_raise(scope, monkeypatch, capsys):
    original = subprocess.Popen
    def launch(argv, **kwargs):
        if 'start_new_session' not in kwargs:
            return original(argv, **kwargs)
        assert set(kwargs['env']) <= {'HOME','PATH','LANG','TMPDIR','DEVELOPER_DIR','GIT_TERMINAL_PROMPT','GIT_CONFIG_GLOBAL','GIT_CONFIG_SYSTEM'}
        assert kwargs['env'].get('HOME') == os.environ.get('HOME')
        return original([sys.executable, '-c', "import sys; print('synthetic compile failed',file=sys.stderr); sys.exit(3)"], **kwargs)
    monkeypatch.setattr(driver.subprocess, 'Popen', launch)
    monkeypatch.setattr(driver, 'process_usage', lambda *_: 0)
    monkeypatch.setattr(driver, 'volume_usage', lambda _: 10**10)
    with pytest.raises(ValueError, match='bounded_phase_failed'):
        driver.bounded_run(driver.bazel_command(scope.verify(), 'ipc'), scope.source, scope.workspace, 'ipc', 10**9,
                           file_limit=driver.PUBLIC_LOG_LIMIT, synthetic_diagnostics=scope)
    receipt = json.loads((scope.workspace / 'ipc.receipt.json').read_text())
    diagnostic = receipt['synthetic_failure_diagnostic']
    assert receipt['exit'] == 3 and receipt['stop_reason'] is None
    path = scope.workspace / diagnostic['file']
    assert driver.digest(path) == diagnostic['sha256']
    value = json.loads(path.read_text())
    assert value['outputs']['stderr']['sanitized_tail'] == 'synthetic compile failed\n'
    assert value['xml']['reason'] == 'xml_missing' and value['acceptance'] is False
    assert len(capsys.readouterr().out.splitlines()) == 1
    assert not (scope.workspace / 'ipc.accepted.json').exists()


def test_source_directory_replacement_denies_and_preserves(scope):
    previous = scope.source.with_name('old-source')
    scope.source.rename(previous)
    scope.source.mkdir()
    marker = scope.source / 'foreign'
    marker.write_text('preserved')
    with pytest.raises(ValueError, match='synthetic_source_identity_changed'):
        scope.verify()
    assert marker.read_text() == 'preserved'


def test_xml_unchanged_old_file_is_diagnostic_not_current_acceptance(scope):
    path = xml_file(scope)
    scope.previous_xml = driver.xml_identity(path)
    value = driver.synthetic_xml_diagnostic(scope)
    assert value['expected_methods_present'] is True and value['fresh'] is False
    assert value['accepted'] is False


def test_unrelated_xml_methods_not_accepted(scope):
    xml_file(scope, b'<testsuite><testcase name="unrelated"/></testsuite>')
    value = driver.synthetic_xml_diagnostic(scope)
    assert value['cases'] == 1 and value['expected_methods_present'] is False and value['accepted'] is False


def test_xml_changing_fd_is_unknown(scope, monkeypatch):
    path = xml_file(scope)
    read = driver.os.read
    def changing(fd, count):
        value = read(fd, count)
        os.utime(path, ns=(1, 1))
        return value
    monkeypatch.setattr(driver.os, 'read', changing)
    value = driver.synthetic_xml_diagnostic(scope)
    assert value['status'] == 'unavailable' and 'sha256' not in value


def test_xml_nonregular_fifo_never_blocks(scope):
    path = xml_file(scope)
    path.unlink()
    os.mkfifo(path)
    assert driver.synthetic_xml_diagnostic(scope)['status'] == 'unavailable'


def test_oversize_output_never_exports_partial(scope, monkeypatch):
    with (scope.workspace / 'out').open('w+b') as stream:
        stream.write(b'a'*100); stream.flush()
        monkeypatch.setattr(driver, 'PUBLIC_LOG_LIMIT', 99)
        assert driver.public_log_diagnostic(stream) == {'status': 'unavailable', 'reason': 'output_identity_or_size'}


def test_changed_identity_during_child_suppresses_content(scope, monkeypatch, capsys):
    original = subprocess.Popen
    def launch(argv, **kwargs):
        if 'start_new_session' not in kwargs:
            return original(argv, **kwargs)
        child = original([sys.executable, '-c', "import sys; print('must-not-export'); sys.exit(3)"], **kwargs)
        (scope.source / 'original-production.swift').write_text('foreign during child')
        return child
    monkeypatch.setattr(driver.subprocess, 'Popen', launch)
    monkeypatch.setattr(driver, 'process_usage', lambda *_: 0)
    monkeypatch.setattr(driver, 'volume_usage', lambda _: 10**10)
    with pytest.raises(ValueError, match='bounded_phase_failed'):
        driver.bounded_run(driver.bazel_command(scope.verify(), 'ipc'), scope.source, scope.workspace, 'ipc', 10**9,
                           file_limit=driver.PUBLIC_LOG_LIMIT, synthetic_diagnostics=scope)
    receipt = json.loads((scope.workspace / 'ipc.receipt.json').read_text())
    assert receipt['synthetic_failure_diagnostic']['status'] == 'unavailable'
    assert 'must-not-export' not in capsys.readouterr().out
    assert not list(scope.workspace.glob('*.synthetic-failure-*'))
    assert (scope.source / 'original-production.swift').read_text() == 'foreign during child'


def test_failure_export_root_replacement_does_not_write_foreign_scope(scope, capsys):
    old = scope.workspace.with_name('old-workspace')
    scope.workspace.rename(old)
    scope.workspace.mkdir()
    receipt = {'exit': 3, 'stop_reason': None}
    driver.export_synthetic_failure(scope, receipt, {}, {'status': 'unavailable'})
    assert receipt['synthetic_failure_diagnostic']['status'] == 'persistence_unavailable'
    assert list(scope.workspace.iterdir()) == []
    assert len(capsys.readouterr().out.splitlines()) == 1


def test_synthetic_suppresses_command_env_and_local_paths(scope):
    payload = b'HOME=/private/owner\n/usr/bin/swift -private-arg\nclang -private-arg\ncompile failed at /private/owner/file.swift:12\n::error::not-command\n'
    with (scope.workspace / 'out').open('w+b') as stream:
        stream.write(payload); stream.flush()
        value = driver.synthetic_log_diagnostic(stream, time.monotonic()+10)
    assert value['sha256'] == hashlib.sha256(payload).hexdigest()
    assert '/private' not in value['sanitized_tail'] and 'private-arg' not in value['sanitized_tail']
    assert 'HOME=' not in value['sanitized_tail'] and 'compile failed at [local-path]' in value['sanitized_tail']


@pytest.mark.parametrize('kind', ['normal', 'zero_bad_xml', 'stop'])
def test_owned_child_success_invalid_xml_and_resource_stop(scope, monkeypatch, capsys, kind):
    original = subprocess.Popen
    children = []
    def launch(argv, **kwargs):
        if 'start_new_session' not in kwargs:
            return original(argv, **kwargs)
        script = "print('synthetic normal')" if kind != 'stop' else "import time; print('started',flush=True); time.sleep(30)"
        child = original([sys.executable, '-c', script], **kwargs)
        children.append(child)
        xml_file(scope, b'<broken' if kind == 'zero_bad_xml' else b'<testsuite><testcase name="testRealSimulatorXCTestExecutes"/></testsuite>')
        return child
    monkeypatch.setattr(driver.subprocess, 'Popen', launch)
    monkeypatch.setattr(driver, 'process_usage', lambda *_: 10**10 if kind == 'stop' else 0)
    monkeypatch.setattr(driver, 'volume_usage', lambda _: 10**10)
    args = (driver.bazel_command(scope.verify(), 'ipc'), scope.source, scope.workspace, 'ipc', 10**9)
    if kind == 'stop':
        with pytest.raises(ValueError, match='bounded_phase_failed'):
            driver.bounded_run(*args, file_limit=driver.PUBLIC_LOG_LIMIT, synthetic_diagnostics=scope)
    else:
        driver.bounded_run(*args, file_limit=driver.PUBLIC_LOG_LIMIT, synthetic_diagnostics=scope)
    assert children and all(child.poll() is not None for child in children)
    raw = json.loads((scope.workspace / 'ipc.receipt.json').read_text())
    output = capsys.readouterr().out
    if kind == 'normal':
        assert raw['exit'] == 0 and 'synthetic_failure_diagnostic' not in raw and not output
    else:
        value = json.loads(output.split(' ', 1)[1])
        assert value['acceptance'] is False
        if kind == 'stop':
            assert raw['stop_reason'] == 'measured_family_plus_simulator_helpers_exceeds_budget'
        else:
            assert raw['exit'] == 0 and value['xml']['status'] == 'unavailable'
    assert not (scope.workspace / 'ipc.accepted.json').exists()
