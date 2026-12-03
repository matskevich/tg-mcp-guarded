"""Phase prerequisite regressions on disposable Git/source/XML; no Apple execution."""
import json
import re
from pathlib import Path

import pytest
from test_driver import driver, fake_tree, report


@pytest.fixture
def phase_boundary(tmp_path, monkeypatch):
    source, _ = fake_tree(tmp_path, monkeypatch)
    workspace = tmp_path / 'fixture'
    manifest = driver.prepare(source, workspace, report(), '27.1')
    fresh = report()
    fresh['runtimes'] += report('26.5')['runtimes']
    monkeypatch.setattr(driver, 'inspect', lambda *args: fresh)
    state = {'xml': 'valid', 'calls': [], 'change': None}

    def run(argv, child_source, work, name, *args, **kwargs):
        state['calls'].append(name)
        raw = {'exit': 0, 'stop_reason': None, 'seconds': 1}
        (work / (name + '.receipt.json')).write_text(json.dumps(raw))
        if name in ('ipc', 'primitive'):
            path = driver.xctest_path(child_source, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            if state['xml'] == 'missing':
                path.unlink(missing_ok=True)
            elif state['xml'] != 'stale':
                expected = ['testRealSimulatorXCTestExecutes'] if name == 'ipc' else re.findall(
                    r'func (test\w+)\(', (driver.HERE / 'LinkedDiscussionRichParagraphLayoutTests.swift').read_text())
                if state['xml'] == 'malformed':
                    path.write_text('<broken')
                else:
                    child = {'skipped': '<skipped/>', 'failure': '<failure/>', 'valid': ''}[state['xml']]
                    path.write_text('<testsuite>' + ''.join(
                        f'<testcase name="{method}">{child}</testcase>' for method in expected) + '</testsuite>')
            if state['change'] == 'production':
                (source / 'original-production.swift').write_text('foreign production change during execution')
            elif state['change'] == 'manifest':
                current = json.loads((work / 'manifest.json').read_text())
                current['foreign_change'] = True
                (work / 'manifest.json').write_text(json.dumps(current))
        return raw

    monkeypatch.setattr(driver, 'bounded_run', run)
    return source, workspace, manifest, state


@pytest.mark.parametrize('bad', ['missing', 'malformed', 'skipped', 'failure'])
def test_exit_zero_invalid_xml_cannot_create_or_reuse_acceptance(phase_boundary, bad):
    _, workspace, _, state = phase_boundary
    driver.execute(workspace, 'ipc')
    assert (workspace / 'ipc.accepted.json').exists()
    state['xml'] = bad
    with pytest.raises((OSError, ValueError, driver.ET.ParseError)):
        driver.execute(workspace, 'ipc')
    assert json.loads((workspace / 'ipc.receipt.json').read_text())['exit'] == 0
    assert not (workspace / 'ipc.accepted.json').exists()
    assert list(workspace.glob('ipc.accepted.previous-*'))
    before = list(state['calls'])
    with pytest.raises(ValueError, match='accepted_phase_missing_stale_or_invalid'):
        driver.execute(workspace, 'primitive')
    assert state['calls'] == before


def test_postconservation_failure_retains_foreign_bytes_but_no_acceptance(phase_boundary):
    source, workspace, _, state = phase_boundary
    driver.execute(workspace, 'ipc')
    state['change'] = 'production'
    with pytest.raises(ValueError, match='original_tracked_source_drift'):
        driver.execute(workspace, 'ipc')
    assert (source / 'original-production.swift').read_text() == 'foreign production change during execution'
    assert json.loads((workspace / 'ipc.receipt.json').read_text())['exit'] == 0
    assert not (workspace / 'ipc.accepted.json').exists()


def test_manifest_change_during_phase_denies_commit(phase_boundary):
    _, workspace, _, state = phase_boundary
    state['change'] = 'manifest'
    with pytest.raises(ValueError, match='phase_manifest_changed'):
        driver.execute(workspace, 'ipc')
    assert not (workspace / 'ipc.accepted.json').exists()


@pytest.mark.parametrize('dependent', ['primitive', 'fullsync'])
@pytest.mark.parametrize('stale', ['missing', 'manifest', 'runtime', 'xml', 'raw'])
def test_missing_or_stale_accepted_prerequisite_denies_before_any_new_process(phase_boundary, stale, dependent):
    _, workspace, _, state = phase_boundary
    driver.execute(workspace, 'ipc')
    accepted_path = workspace / 'ipc.accepted.json'
    if stale == 'missing':
        accepted_path.unlink()
    elif stale == 'manifest':
        path = workspace / 'manifest.json'
        value = json.loads(path.read_text())
        value['different_manifest_generation'] = True
        path.write_text(json.dumps(value))
    elif stale == 'runtime':
        value = json.loads(accepted_path.read_text())
        value['runtime']['identifier'] = 'stale-runtime'
        accepted_path.write_text(json.dumps(value))
    elif stale == 'xml':
        source = json.loads((workspace / 'manifest.json').read_text())['source']
        driver.xctest_path(source, 'ipc').write_text('<testsuite/>')
    else:
        path = workspace / 'ipc.receipt.json'
        value = json.loads(path.read_text())
        value['seconds'] = 999
        path.write_text(json.dumps(value))
    before = list(state['calls'])
    with pytest.raises(ValueError, match='accepted_phase_missing_stale_or_invalid'):
        driver.execute(workspace, dependent)
    assert state['calls'] == before


def test_current_valid_acceptance_bound_to_manifest_runtime_xml_and_raw_receipt(phase_boundary):
    _, workspace, manifest, state = phase_boundary
    result = driver.execute(workspace, 'ipc')
    accepted = json.loads((workspace / 'ipc.accepted.json').read_text())
    assert result['accepted_phase'] == accepted
    assert accepted['manifest_sha256'] == driver.digest(workspace / 'manifest.json')
    assert accepted['runtime'] == manifest['runtime']
    assert accepted['actual_tests'] == driver.xctest_results(Path(manifest['source']), 'ipc')
    assert accepted['raw_receipt_sha256'] == driver.digest(workspace / 'ipc.receipt.json')
    assert driver.execute(workspace, 'primitive')['accepted_phase']['accepted'] is True
    assert state['calls'] == ['egress', 'ipc', 'egress', 'primitive']


def test_new_exit_zero_with_unchanged_old_xml_is_not_fresh_acceptance(phase_boundary):
    _, workspace, _, state = phase_boundary
    driver.execute(workspace, 'ipc')
    state['xml'] = 'stale'
    with pytest.raises(ValueError, match='actual_xctest_xml_not_refreshed'):
        driver.execute(workspace, 'ipc')
    assert not (workspace / 'ipc.accepted.json').exists()


def test_old_success_invalidated_even_when_new_attempt_fails_early(phase_boundary):
    source, workspace, _, _ = phase_boundary
    driver.execute(workspace, 'ipc')
    (source / 'original-production.swift').write_text('foreign before attempt')
    with pytest.raises(ValueError, match='original_tracked_source_drift'):
        driver.execute(workspace, 'ipc')
    assert not (workspace / 'ipc.accepted.json').exists()
    assert (source / 'original-production.swift').read_text() == 'foreign before attempt'


def test_fullsync_current_valid_ipc_prerequisite_does_not_claim_suite_acceptance(phase_boundary):
    _, workspace, _, state = phase_boundary
    driver.execute(workspace, 'ipc')
    result = driver.execute(workspace, 'fullsync')
    assert state['calls'] == ['egress', 'ipc', 'egress', 'fullsync']
    assert result['accepted_phase'] is None
    assert not (workspace / 'fullsync.accepted.json').exists()
