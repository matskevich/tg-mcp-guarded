"""Pure/disposable source checks; none is Apple, simulator, network or CI acceptance."""
import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location('simdriver', Path(__file__).with_name('driver.py'))
driver = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(driver)


def report(version='27.1'):
    return {'bazel': '/disposable/bazel-9.2.0', 'runtimes': [{'version': version, 'isAvailable': True,
        'identifier': 'com.apple.CoreSimulator.SimRuntime.iOS-' + version.replace('.', '-')}],
        'device_types': [{'name': 'iPhone 17'}], 'memory_bytes': 7 * 1024 ** 3}


def fake_tree(tmp_path, monkeypatch):
    source = tmp_path / 'upstream'
    build = source / 'submodules/InstantPageUI/BUILD'
    build.parent.mkdir(parents=True)
    (build.parent / 'Tests').mkdir()
    build.write_text('swift_library(name = "InstantPageUI")\n')
    monkeypatch.setattr(driver, 'BUILD_SHA', driver.digest(build))
    (source / 'original-production.swift').write_text('original production')
    (build.parent / 'Tests/OriginalTests.swift').write_text('original assertions')
    (source / '.gitignore').write_text('bazel-*\n')
    for args in (['git', 'init', '-q'], ['git', 'add', '.'],
                 ['git', '-c', 'user.name=fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '-qm', 'fixture']):
        subprocess.run(args, cwd=source, check=True, capture_output=True)
    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=source, text=True).strip()
    monkeypatch.setattr(driver, 'UPSTREAM', head)
    return source, build


def test_original_fixture_and_negative_preserved():
    assert driver.digest(driver.HERE / 'LinkedDiscussionRichParagraphLayoutTests.swift') == driver.FIXTURE_SHA
    source = (driver.HERE / 'LinkedDiscussionRichParagraphLayoutTests.swift').read_text()
    assert source.count('func test') == 2
    assert '12086' in source and 'layoutTextItem' in source
    assert 'layoutInstantPageV2(' not in source
    assert 'layoutBlockSequence(' not in source


def test_config_is_simulator_only_without_signing_or_api_authority():
    config = driver.configuration('/disposable/bazel')
    assert config['telegram_aps_environment'] == '' and config['telegram_team_id'] == ''
    assert config['telegram_api_id'] == '0' and config['telegram_api_hash'] == ''
    assert config['telegram_use_xcode_managed_codesigning'] is False
    assert config['telegram_enable_siri'] is config['telegram_enable_icloud'] is False
    assert config['telegram_bundle_id'] != 'ph.telegra.Telegraph'


def test_runtime_characterization_never_claims_pinned_device():
    value = driver.select_runtime(report(), '27.1')
    assert value['acceptance'] == '27.x_characterization_only'
    assert value['intended_device_accepted'] is False
    assert driver.select_runtime(report('26.5'), '26.5')['acceptance'] == 'pinned_simulator'


@pytest.mark.parametrize('version', ['26.4', '28.0', '27.1\n)', '27', '27.1;exit'])
def test_unreviewed_or_injected_runtime_denied(version):
    with pytest.raises(ValueError):
        driver.select_runtime(report(), version)


@pytest.mark.parametrize('change', ['unavailable', 'wrong_version', 'device_missing', 'duplicate'])
def test_actual_runtime_identity_required(change):
    value = report()
    if change == 'unavailable':
        value['runtimes'][0]['isAvailable'] = False
    elif change == 'wrong_version':
        value['runtimes'][0]['version'] = '26.5'
    elif change == 'device_missing':
        value['device_types'] = []
    else:
        value['runtimes'] *= 2
    with pytest.raises(ValueError):
        driver.select_runtime(value, '27.1')


def test_exact_prepare_production_prefix_and_rollback(tmp_path, monkeypatch):
    source, build = fake_tree(tmp_path, monkeypatch)
    original = build.read_bytes()
    workspace = tmp_path / 'fixture'
    manifest = driver.prepare(source, workspace, report(), '27.1')
    assert build.read_bytes().startswith(original)
    assert build.read_bytes() == original + (workspace / 'alias.bzl.txt').read_bytes()
    assert 'os_version = "27.1"' in build.read_text()
    assert manifest['execution_accepted'] is False
    assert list((workspace / 'configuration/provisioning').iterdir()) == [workspace / 'configuration/provisioning/BUILD']
    assert (workspace / 'configuration/provisioning/BUILD').read_text() == 'exports_files([])\n'
    assert driver.rollback(workspace)['rollback'] == 'exact_four_test_paths'
    assert build.read_bytes() == original
    assert [p.name for p in (source / 'submodules/InstantPageUI/Tests').iterdir()] == ['OriginalTests.swift']
    assert not (source / 'submodules/InstantPageUI/Issue89Readiness').exists()


def test_wrong_source_and_existing_workspace_deny(tmp_path, monkeypatch):
    source, build = fake_tree(tmp_path, monkeypatch)
    original = build.read_bytes()
    monkeypatch.setattr(driver, 'command', lambda *args, **kw: 'wrong')
    with pytest.raises(ValueError, match='wrong_source_revision'):
        driver.prepare(source, tmp_path / 'fixture', report(), '27.1')
    assert build.read_bytes() == original


def test_rollback_drift_preserves_changed_files(tmp_path, monkeypatch):
    source, build = fake_tree(tmp_path, monkeypatch)
    workspace = tmp_path / 'fixture'
    driver.prepare(source, workspace, report(), '27.1')
    build.write_text(build.read_text() + '# another writer\n')
    changed = build.read_bytes()
    with pytest.raises(ValueError, match='original_tracked_source_drift'):
        driver.rollback(workspace)
    assert build.read_bytes() == changed


def test_fullsync_all_four_patterns_no_filter_and_jobs_two():
    manifest = {'workspace': '/disposable', 'report': report()}
    argv = driver.bazel_command(manifest, 'fullsync')
    assert argv[argv.index('--') + 1:] == driver.SYNC
    assert len(driver.SYNC) == 4
    assert not any('test_filter' in part for part in argv)
    assert '--jobs=2' in argv and '--local_test_jobs=2' in argv
    assert '--nofetch' in argv and '--batch' in argv
    assert '--ios_multi_cpus=sim_arm64' in argv
    assert '--cache_test_results=no' in argv and '--keep_going' in argv
    assert '--//Telegram:disableProvisioningProfiles' in argv
    primitive = driver.bazel_command(manifest, 'primitive')
    assert primitive[-1] == driver.PRIMITIVE
    assert '--test_filter=LinkedDiscussionRichParagraphLayoutTests' in primitive


def test_real_home_unchanged_and_no_secret_environment(monkeypatch):
    original_home = os.environ.get('HOME')
    monkeypatch.setenv('SHOULD_NOT_PASS_SECRET', 'synthetic-do-not-forward')
    captured = {}

    def run(argv, **kwargs):
        captured.update(kwargs)
        return subprocess.CompletedProcess(argv, 0, stdout='ok')

    monkeypatch.setattr(driver.subprocess, 'run', run)
    assert driver.command(['fixture']) == 'ok'
    assert captured['env'].get('HOME') == original_home
    assert 'SHOULD_NOT_PASS_SECRET' not in captured['env']


def test_no_download_auth_or_dispatch_entrypoint():
    source = Path(driver.__file__).read_text()
    assert 'urllib' not in source and 'requests.' not in source
    assert 'workflow_dispatch' not in source
    assert 'deny network*' in driver.DENY
    assert driver.BAZEL_URL.endswith('/9.2.0/bazel-9.2.0-darwin-arm64')
    assert driver.BAZEL_SHA == 'dd466352a3e4d3581b8898740ee1ff208866ccbe25f8d367c5dcb950219587e6'


@pytest.mark.parametrize('bad', ['missing', 'empty', 'lfs'])
def test_real_resources_fail_closed(tmp_path, bad):
    paths = ['Telegram/Telegram-iOS/en.lproj/Localizable.strings',
             'build-system/GenerateStrings/GenerateStrings.py',
             'submodules/TelegramUI/BUILD', 'Tests/ComposerHarness/BUILD']
    for path in paths:
        p = tmp_path / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text('fixture-public-source')
    target = tmp_path / paths[0]
    if bad == 'missing':
        target.unlink()
    else:
        target.write_text('' if bad == 'empty' else 'version https://git-lfs.github.com/spec/v1')
    with pytest.raises(ValueError):
        driver.source_resources(tmp_path)


def test_family_measurement_includes_descendants_and_shared_simulator_helpers(monkeypatch):
    monkeypatch.setattr(driver, 'resource_command', lambda *args: '10 1 5 fixture\n11 10 7 swiftc\n12 11 8 clang\n20 1 9 CoreSimulator\n99 1 999 unrelated')
    known = set()
    assert driver.process_usage(10, known) == (5 + 7 + 8 + 9) * 1024
    assert known == {10, 11, 12}


def test_apple_execution_cannot_be_claimed_from_linux():
    if driver.platform.system() != 'Darwin':
        with pytest.raises(ValueError, match='actual_apple_arm64_required'):
            driver.inspect('/not-executed-bazel', '/not-read-source')


@pytest.mark.parametrize('change', ['production', 'original_test', 'head', 'foreign_untracked'])
def test_original_source_or_head_drift_denies_execute_and_rollback_preserving_foreign_bytes(tmp_path, monkeypatch, change):
    source, _ = fake_tree(tmp_path, monkeypatch)
    workspace = tmp_path / 'fixture'
    driver.prepare(source, workspace, report(), '27.1')
    foreign = source / 'original-production.swift'
    if change == 'production':
        foreign.write_text('foreign production change')
    elif change == 'original_test':
        foreign = source / 'submodules/InstantPageUI/Tests/OriginalTests.swift'
        foreign.write_text('foreign original assertion change')
    elif change == 'foreign_untracked':
        foreign = source / 'new-foreign.swift'
        foreign.write_text('untracked foreign source')
    else:
        subprocess.run(['git', '-c', 'user.name=fixture', '-c', 'user.email=fixture@example.invalid',
                        'commit', '--allow-empty', '-qm', 'foreign head'], cwd=source, check=True)
    before = foreign.read_bytes()
    for operation in (lambda: driver.execute(workspace, 'analysis'), lambda: driver.rollback(workspace)):
        with pytest.raises(ValueError, match='preserve_foreign_bytes'):
            operation()
        assert foreign.read_bytes() == before
    assert (source / 'submodules/InstantPageUI/Tests/LinkedDiscussionRichParagraphLayoutTests.swift').exists()


def test_ignored_bazel_outputs_do_not_waive_original_source_conservation(tmp_path, monkeypatch):
    source, _ = fake_tree(tmp_path, monkeypatch)
    workspace = tmp_path / 'fixture'
    manifest = driver.prepare(source, workspace, report(), '27.1')
    outputs = source / 'bazel-out'
    outputs.mkdir()
    (outputs / 'generated').write_text('fixture generated output')
    assert driver.conserve_source(manifest)['all_original_tracked_source_verified'] is True
    (source / 'original-production.swift').write_text('foreign change')
    with pytest.raises(ValueError, match='original_tracked_source_drift'):
        driver.conserve_source(manifest)
