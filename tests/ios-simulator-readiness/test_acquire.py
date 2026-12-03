"""Synthetic bootstrap boundaries only; no Apple/toolchain/download/GitHub calls."""
import hashlib
import importlib.util
import os
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).parent
SPEC = importlib.util.spec_from_file_location('driver', HERE / 'driver.py')
driver = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(driver)
previous_driver = sys.modules.get('driver')
sys.modules['driver'] = driver
try:
    SPEC = importlib.util.spec_from_file_location('acquisition', HERE / 'acquire.py')
    acquire = importlib.util.module_from_spec(SPEC)
    SPEC.loader.exec_module(acquire)
finally:
    if previous_driver is None:
        del sys.modules['driver']
    else:
        sys.modules['driver'] = previous_driver


@pytest.mark.parametrize('url', ['http://github.com/repo', 'https://telegram.org/source',
    'https://github.com.attacker.invalid/repo', 'https://secret@github.com/source',
    'https://github.com:8080/source', 'file:///owner/session'])
def test_unknown_or_credentialed_origin_denied(url):
    with pytest.raises(ValueError, match='unreviewed_public_dependency_origin'):
        acquire.check_url(url)


def test_explicit_download_policy_blocks_unknown_hosts():
    policy = acquire.downloader_policy()
    assert 'block *' in policy and 'allow github.com' in policy and 'allow bcr.bazel.build' in policy
    assert 'telegram.org' not in policy and 'openai.com' not in policy
    assert acquire.driver.DENY != acquire.FETCH_POLICY
    assert 'deny network*' in acquire.driver.DENY


def test_environment_original_home_no_owner_credentials(monkeypatch):
    home = os.environ.get('HOME')
    monkeypatch.setenv('GITHUB_TOKEN', 'synthetic-not-an-actual-token')
    monkeypatch.setenv('HTTPS_PROXY', 'synthetic-not-a-real-proxy')
    env = acquire.clean_environment()
    assert env.get('HOME') == home
    assert 'GITHUB_TOKEN' not in env and 'HTTPS_PROXY' not in env
    assert env['GIT_CONFIG_GLOBAL'] == env['GIT_CONFIG_SYSTEM'] == '/dev/null'


def test_actual_acquisition_not_called_on_linux(tmp_path):
    if acquire.platform.system() != 'Darwin':
        with pytest.raises(ValueError, match='actual_standard_apple_runner_required'):
            acquire.run(tmp_path / 'not-created', 'installed-27')
        assert not (tmp_path / 'not-created').exists()


def test_exact_workflow_one_standard_public_job_no_secret_or_dispatch():
    root = HERE.parents[1]
    text = (root / '.github/workflows/ios-linked-discussion-readiness.yml').read_text()
    assert 'runs-on: xcode-27' in text and 'timeout-minutes: 60' in text
    assert 'github.event.repository.private == false' in text
    assert 'persist-credentials: false' in text and 'contents: read' in text
    assert 'secrets.' not in text and 'workflow_dispatch' not in text
    assert 'upload-artifact' not in text and 'actions/cache' not in text
    assert text.count('runs-on:') == 1
    assert '--phase primitive' in text and 'for phase in analysis ipc' in text
    assert '--phase fullsync' not in text
    assert 'env -i HOME="$HOME"' in text


def test_ipc_requires_actual_expected_xctest_not_exit_zero(tmp_path):
    folder = tmp_path / 'bazel-testlogs/submodules/InstantPageUI/Issue89IPCProbe'
    folder.mkdir(parents=True)
    xml = folder / 'test.xml'
    xml.write_text('<testsuite tests="0"/>')
    with pytest.raises(ValueError):
        driver.xctest_results(tmp_path, 'ipc')
    xml.write_text('<testsuite><testcase name="testOtherMethod"/></testsuite>')
    with pytest.raises(ValueError):
        driver.xctest_results(tmp_path, 'ipc')
    xml.write_text('<testsuite><testcase name="testRealSimulatorXCTestExecutes"><skipped/></testcase></testsuite>')
    with pytest.raises(ValueError):
        driver.xctest_results(tmp_path, 'ipc')
    xml.write_text('<testsuite><testcase name="testRealSimulatorXCTestExecutes"/></testsuite>')
    assert driver.xctest_results(tmp_path, 'ipc')['methods_verified'] == ['testRealSimulatorXCTestExecutes']


def test_binary_digest_mismatch_denies_without_executing(tmp_path, monkeypatch):
    class Response:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self, size):
            if getattr(self, 'done', False): return b''
            self.done = True
            return b'synthetic-not-a-bazel-binary'

    class Opener:
        def open(self, *args, **kwargs): return Response()

    monkeypatch.setattr(acquire.urllib.request, 'build_opener', lambda *args: Opener())
    target = tmp_path / 'not-executed-binary'
    with pytest.raises(ValueError, match='official_bazel_digest_mismatch'):
        acquire.download_bazel(target)
    assert hashlib.sha256(target.read_bytes()).hexdigest() != driver.BAZEL_SHA
