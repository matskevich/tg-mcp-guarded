"""Synthetic public child outputs only; no Apple/network/provider execution."""
import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location('diagnostic_driver', Path(__file__).with_name('driver.py'))
driver = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(driver)


def diagnostic(tmp_path, payload):
    with (tmp_path / 'owned-output').open('w+b') as stream:
        stream.write(payload)
        stream.flush()
        return driver.public_log_diagnostic(stream)


@pytest.mark.parametrize('size', [0, 1, 4096, 4097, 100000])
def test_exact_digest_and_capped_tail(tmp_path, size):
    payload = b'x' * size
    value = diagnostic(tmp_path, payload)
    assert value['status'] == 'available'
    assert value['bytes'] == size
    assert value['sha256'] == hashlib.sha256(payload).hexdigest()
    assert value['tail_bytes'] == min(size, 4096)
    assert value['truncated'] == (size > 4096)


def test_closed_output_is_unavailable_not_empty(tmp_path):
    stream = (tmp_path / 'out').open('w+b')
    stream.close()
    assert driver.public_log_diagnostic(stream) == {'status': 'unavailable', 'reason': 'output_unreadable'}


def test_replaced_path_never_reads_foreign_bytes(tmp_path):
    path = tmp_path / 'out'
    with path.open('w+b') as stream:
        stream.write(b'child')
        stream.flush()
        path.unlink()
        path.symlink_to(tmp_path / 'foreign')
        (tmp_path / 'foreign').write_text('private-foreign')
        value = driver.public_log_diagnostic(stream)
    assert value['sanitized_tail'] == 'child'
    assert (tmp_path / 'foreign').read_text() == 'private-foreign'


def test_redacts_synthetic_credentials_and_workflow_controls(tmp_path, capsys):
    value = diagnostic(tmp_path, b'https://user:pass@example.invalid/repo?token=secret#fragment\nAuthorization: Bearer abc\npassword=hidden\n::error::not-a-command')
    driver.export_public_failure(tmp_path, 'source-0', {'exit': 1, 'stop_reason': None}, {'stderr': value})
    text = capsys.readouterr().out
    assert len(text.splitlines()) == 1
    assert text.startswith('PUBLIC_ACQUISITION_FAILURE {')
    for private in ['user:pass', 'secret', 'fragment', 'hidden', 'abc']:
        assert private not in text


@pytest.mark.parametrize('enabled', [True, False])
def test_actual_child_failure_persists_exports_before_raise(tmp_path, monkeypatch, capsys, enabled):
    original = subprocess.Popen
    def launch(argv, **kwargs):
        # Linux-only synthetic child substitutes sandbox-exec, keeps driver env/FDs.
        assert kwargs['env'].get('GIT_TERMINAL_PROMPT') == '0'
        return original([sys.executable, '-c', "import sys; print('public stdout'); print('public failure',file=sys.stderr); sys.exit(1)"], **kwargs)
    monkeypatch.setattr(driver.subprocess, 'Popen', launch)
    monkeypatch.setattr(driver, 'process_usage', lambda *_: 0)
    monkeypatch.setattr(driver.os, 'statvfs', lambda _: type('FS', (), {'f_bavail': 10**9, 'f_frsize': 4096})())
    with pytest.raises(ValueError, match='bounded_phase_failed'):
        driver.bounded_run(['unused'], tmp_path, tmp_path, 'source-0', 1024**3,
                           public_acquisition_diagnostics=enabled, file_limit=1024**2)
    receipt = json.loads((tmp_path / 'source-0.receipt.json').read_text())
    assert receipt['exit'] == 1 and receipt['stop_reason'] is None
    exported = capsys.readouterr().out
    if enabled:
        failure = tmp_path / 'source-0.failure.json'
        assert receipt['failure_diagnostic']['sha256'] == driver.digest(failure)
        value = json.loads(failure.read_text())
        assert value['outputs']['stderr']['sanitized_tail'] == 'public failure\n'
        assert 'PUBLIC_ACQUISITION_FAILURE' in exported
    else:
        assert not exported and 'failure_diagnostic' not in receipt


@pytest.mark.parametrize('name,limit', [('ipc', 1024), ('../source-0', 1024), ('source-0', None), ('source-0', 1024**3)])
def test_unknown_or_unbounded_scope_denied_before_launch(tmp_path, name, limit):
    with pytest.raises(ValueError, match='unreviewed_public_diagnostic_scope'):
        driver.bounded_run([], tmp_path, tmp_path, name, 1024,
                           file_limit=limit, public_acquisition_diagnostics=True)


def test_missing_output_and_persistence_failure_are_exported(tmp_path, monkeypatch, capsys):
    value = {'status': 'unavailable', 'reason': 'output_unreadable'}
    receipt = {'exit': 1, 'stop_reason': None}
    driver.export_public_failure(tmp_path / 'missing-directory', 'source-0', receipt, {'stderr': value})
    assert receipt['failure_diagnostic']['status'] == 'persistence_unavailable'
    assert json.loads(capsys.readouterr().out.split(' ', 1)[1])['outputs']['stderr'] == value


def test_sampled_stop_keeps_reason_and_exports_owned_output(tmp_path, monkeypatch, capsys):
    original = subprocess.Popen
    def launch(argv, **kwargs):
        return original([sys.executable, '-c', "import time; print('started',flush=True); time.sleep(30)"], **kwargs)
    monkeypatch.setattr(driver.subprocess, 'Popen', launch)
    monkeypatch.setattr(driver, 'process_usage', lambda *_: 2048)
    monkeypatch.setattr(driver.os, 'statvfs', lambda _: type('FS', (), {'f_bavail': 10**9, 'f_frsize': 4096})())
    with pytest.raises(ValueError, match='bounded_phase_failed'):
        driver.bounded_run([], tmp_path, tmp_path, 'public-submodules-1', 1,
                           file_limit=1024**2, public_acquisition_diagnostics=True)
    value = json.loads((tmp_path / 'public-submodules-1.failure.json').read_text())
    assert value['stop_reason'] == 'measured_family_plus_simulator_helpers_exceeds_budget'
    assert value['exit'] != 0
    assert 'PUBLIC_ACQUISITION_FAILURE' in capsys.readouterr().out
