"""Original sampled policy, held-directory identity, compact legacy pytest IDs."""
import os
import subprocess

import pytest
from test_acquire import driver


def test_known_creation_after_enumeration_completes_not_stable_membership(tmp_path, monkeypatch):
    root = tmp_path / 'scope'; root.mkdir(); (root / 'existing').write_bytes(b'x' * 4096)
    native = driver.os.scandir
    count = []
    class Creating:
        def __init__(self, fd):
            self.fd = fd
            with native(fd) as entries: self.items = list(entries)
        def __enter__(self): return iter(self.items)
        def __exit__(self, *args):
            count.append(1)
            (root / ('created' + str(len(count)))).write_bytes(b'y' * 4096)
            os.utime(root, ns=(len(count), len(count)))
    monkeypatch.setattr(driver.os, 'scandir', Creating)
    monkeypatch.setattr(driver.os, 'supports_fd', driver.os.supports_fd | {Creating})
    with driver.ScopedDiskSampler(root) as sampler:
        value = sampler.sample()
    assert count == [1] and value['passes'] == 1 and value['local_subtree_rescans'] == 0
    assert value['metadata_observations']['directory_membership'] == 1
    assert value['metadata_changes_observed'] >= 1
    assert value['bytes'] < driver.disk_usage(root)
    assert value['membership_window'] == 'complete_observational_enumerations_not_stable_membership'


def test_child_descriptor_alive_through_parent_binding_check(tmp_path, monkeypatch):
    root = tmp_path / 'scope'; root.mkdir(); (root / 'child').mkdir(); (root / 'child/file').write_bytes(b'x')
    native_open, native_stat = driver.os.open, driver.os.stat
    child_fds, checked = [], []
    def opened(name, *args, **kwargs):
        fd = native_open(name, *args, **kwargs)
        if name == 'child': child_fds.append(fd)
        return fd
    def lookup(name, *args, **kwargs):
        if name == 'child' and child_fds:
            # A post-walk lookup must not occur after closing this identity pin.
            os.fstat(child_fds[-1]); checked.append(True)
        return native_stat(name, *args, **kwargs)
    monkeypatch.setattr(driver.os, 'open', opened)
    monkeypatch.setattr(driver.os, 'stat', lookup)
    monkeypatch.setattr(driver.os, 'supports_dir_fd', driver.os.supports_dir_fd | {opened, lookup})
    with driver.ScopedDiskSampler(root) as sampler: value = sampler.sample()
    assert checked and value['bytes'] == driver.disk_usage(root)
    for fd in child_fds:
        with pytest.raises(OSError): os.fstat(fd)


def test_live_child_metadata_change_is_known_not_inode_generation(tmp_path, monkeypatch):
    root = tmp_path / 'scope'; root.mkdir(); child = root / 'child'; child.mkdir(); (child / 'existing').write_bytes(b'x')
    native = driver.ScopedDiskSampler.walk
    fired = []
    def after(self, fd, depth):
        value = native(self, fd, depth)
        if depth == 1 and not fired:
            fired.append(True); (child / 'late-created').write_bytes(b'y' * 4096)
            os.utime(child, ns=(1, 1))
        return value
    monkeypatch.setattr(driver.ScopedDiskSampler, 'walk', after)
    with driver.ScopedDiskSampler(root) as sampler: value = sampler.sample()
    assert fired and value['metadata_observations']['child_metadata'] >= 1
    assert value['churn_origins']['inode_generation'] == 0 and value['local_subtree_rescans'] == 0


def test_fixed_origin_vocabulary_and_no_paths(tmp_path):
    with pytest.raises(ValueError, match='unknown_disk_churn_origin'):
        driver._DiskChurn('verified_absence', '/private/no-log')
    error = driver._DiskChurn('verified_metadata_change', 'inode_generation')
    assert error.origin == 'inode_generation'


def test_collection_nodeids_compact_with_legacy_pytest_payload_unchanged():
    # Inspect the exact existing parametrization, not a smaller replacement.
    import test_synthetic_diagnostics as module
    mark = next(m for m in module.test_corrupt_or_unbounded_xml_is_unknown_not_pass.pytestmark if m.name == 'parametrize')
    ids = mark.kwargs['ids']
    values = mark.args[1]
    assert ids == ['broken-xml', 'entity-xml', 'nonutf8-xml', 'oversize-1mib']
    assert len(values[-1][0]) == 1024**2 + 1 and values[-1][0] == b'x' * (1024**2 + 1)
    assert max(map(len, ids)) < 32


def test_current_pytest_env_and_small_git_subprocess_are_bounded():
    # Do NOT strip PYTEST_CURRENT_TEST or other environment to conceal E2BIG.
    identity = os.environ.get('PYTEST_CURRENT_TEST', '')
    assert 0 < len(identity.encode()) < 4096
    result = subprocess.run(['git', '--version'], capture_output=True, check=True, text=True)
    assert result.stdout.startswith('git version')
