"""Identity-bound local inventories on disposable own trees; no Apple/provider I/O."""
import errno
import os
import stat

import pytest
from test_acquire import driver


def branches(tmp_path):
    root = tmp_path / 'scope'
    root.mkdir()
    for name in ('a', 'b'):
        (root / name).mkdir()
        (root / name / 'victim').write_bytes(b'x' * 8192)
        (root / name / 'stable').write_bytes(b'y' * 4096)
    return root


def install_churn(root, monkeypatch, operation):
    native = driver.os.stat
    pins = {(root / name).stat().st_ino: name for name in ('a', 'b')}
    fired = []
    def change(path, *args, **kwargs):
        fd = kwargs.get('dir_fd')
        name = pins.get(os.fstat(fd).st_ino) if fd is not None else None
        if path == 'victim' and name is not None and name not in fired:
            fired.append(name)
            if operation == 'rename': (root / name / 'victim').rename(root / name / 'renamed')
            else: (root / name / 'victim').unlink()
            if operation == 'create': (root / name / 'created').write_bytes(b'z' * 16384)
        return native(path, *args, **kwargs)
    monkeypatch.setattr(driver.os, 'stat', change)
    monkeypatch.setattr(driver.os, 'supports_dir_fd', driver.os.supports_dir_fd | {change})
    return fired


@pytest.mark.parametrize('operation', ['delete', 'rename', 'create'])
def test_two_actual_verified_absences_complete_local_ledgers(tmp_path, monkeypatch, operation):
    root = branches(tmp_path)
    fired = install_churn(root, monkeypatch, operation)
    with driver.ScopedDiskSampler(root) as sampler:
        value = sampler.sample()
    assert len(fired) == 2
    assert value['verified_churn']['verified_absence'] == 2
    assert value['local_subtree_rescans'] == 2 and value['passes'] == 1
    assert value['ledger_complete'] is True
    assert value['bytes'] == driver.disk_usage(root)
    assert value['seconds'] < 30 and value['entries_visited_total'] < 1000000


def test_discarded_subtree_never_leaves_old_inode_contributions(tmp_path, monkeypatch):
    root = branches(tmp_path)
    native_stat, native_scan = driver.os.stat, driver.os.scandir
    target = (root / 'a').stat().st_ino
    fired = []
    class Ordered:
        def __init__(self, fd):
            with native_scan(fd) as items: self.items = sorted(items, key=lambda x: x.name)
        def __enter__(self): return iter(self.items)
        def __exit__(self, *args): pass
    def change(name, *args, **kwargs):
        fd = kwargs.get('dir_fd')
        if name == 'victim' and fd is not None and os.fstat(fd).st_ino == target and not fired:
            # stable was already accounted. Invalidating victim lookup must
            # discard that contribution too, not silently skip a failed entry.
            fired.append(True)
            (root / 'a/stable').unlink(); (root / 'a/victim').unlink()
        return native_stat(name, *args, **kwargs)
    monkeypatch.setattr(driver.os, 'stat', change)
    monkeypatch.setattr(driver.os, 'supports_dir_fd', driver.os.supports_dir_fd | {change})
    monkeypatch.setattr(driver.os, 'scandir', Ordered)
    monkeypatch.setattr(driver.os, 'supports_fd', driver.os.supports_fd | {Ordered})
    with driver.ScopedDiskSampler(root) as sampler: value = sampler.sample()
    assert fired and value['bytes'] == driver.disk_usage(root)
    assert value['local_subtree_rescans'] == 1 and value['verified_churn']['verified_absence'] == 1
    assert value['unique_nodes_in_completed_pass'] == 5


def test_hardlinks_across_completed_subtrees_count_once(tmp_path):
    root = branches(tmp_path)
    os.link(root / 'a/stable', root / 'b/hard')
    with driver.ScopedDiskSampler(root) as sampler: value = sampler.sample()
    assert value['bytes'] == driver.disk_usage(root)
    assert value['unique_nodes_in_completed_pass'] == 7


def test_file_shrink_uses_conservative_before_after_blocks(tmp_path, monkeypatch):
    root = branches(tmp_path)
    path = root / 'a/victim'
    path.write_bytes(b'x' * 65536)
    before = path.stat().st_blocks * 512
    native = driver.os.stat
    count = []
    def shrink(name, *args, **kwargs):
        value = native(name, *args, **kwargs)
        fd = kwargs.get('dir_fd')
        if name == 'victim' and fd is not None and os.fstat(fd).st_ino == (root / 'a').stat().st_ino:
            count.append(1)
            if len(count) == 1: path.write_bytes(b'x')
        return value
    monkeypatch.setattr(driver.os, 'stat', shrink)
    monkeypatch.setattr(driver.os, 'supports_dir_fd', driver.os.supports_dir_fd | {shrink})
    with driver.ScopedDiskSampler(root) as sampler: value = sampler.sample()
    assert count and before > path.stat().st_blocks * 512
    assert value['bytes'] >= driver.disk_usage(root)
    assert value['metadata_changes_observed'] >= 1
    # A conservative sample may stop at a threshold even after shrink, by design.
    assert value['bytes'] - driver.disk_usage(root) <= before


@pytest.mark.parametrize('fault', [errno.EACCES, errno.EIO, errno.ESTALE])
def test_unknown_error_in_second_subtree_never_accepts_first(tmp_path, monkeypatch, fault):
    root = branches(tmp_path)
    native = driver.os.stat
    def fail(name, *args, **kwargs):
        fd = kwargs.get('dir_fd')
        if name == 'victim' and fd is not None and os.fstat(fd).st_ino == (root / 'b').stat().st_ino:
            raise OSError(fault, 'not-exported')
        return native(name, *args, **kwargs)
    monkeypatch.setattr(driver.os, 'stat', fail)
    monkeypatch.setattr(driver.os, 'supports_dir_fd', driver.os.supports_dir_fd | {fail})
    with driver.ScopedDiskSampler(root) as sampler:
        with pytest.raises(driver.ObservationUnavailable) as caught: sampler.sample()
        assert sampler.last is None
    assert caught.value.detail['errno'] == fault
    assert caught.value.detail['disk_sampling']['partial_total_accepted'] is False


def test_complete_local_sample_never_reuses_previous_sample(tmp_path, monkeypatch):
    root = branches(tmp_path)
    with driver.ScopedDiskSampler(root) as sampler:
        previous = sampler.sample()
        native = driver.os.stat
        def fail(name, *args, **kwargs):
            if name == 'victim': raise OSError(errno.EIO, 'not-exported')
            return native(name, *args, **kwargs)
        monkeypatch.setattr(driver.os, 'stat', fail)
        with pytest.raises(driver.ObservationUnavailable): sampler.sample()
        assert sampler.last is previous


def test_creation_during_enumeration_is_observed_not_forced_stable_membership(tmp_path, monkeypatch):
    root = branches(tmp_path)
    native = driver.os.stat
    fired = []
    def create(name, *args, **kwargs):
        fd = kwargs.get('dir_fd')
        if name == 'stable' and fd is not None and not fired:
            parent = next((root / n for n in ('a','b') if (root / n).stat().st_ino == os.fstat(fd).st_ino), None)
            if parent:
                fired.append(True); (parent / 'late-created').write_bytes(b'z' * 32768)
                os.utime(parent, ns=(1, 1))
        return native(name, *args, **kwargs)
    monkeypatch.setattr(driver.os, 'stat', create)
    monkeypatch.setattr(driver.os, 'supports_dir_fd', driver.os.supports_dir_fd | {create})
    with driver.ScopedDiskSampler(root) as sampler:
        value = sampler.sample()
        next_sample = sampler.sample()
    assert fired and next_sample['bytes'] == driver.disk_usage(root)
    assert value['metadata_observations']['directory_membership'] >= 1
    assert value['local_subtree_rescans'] == 0
    assert value['global_instant_or_window_upper_bound'] is False


def test_duplicate_directory_or_inode_generation_ambiguity_fails_closed(tmp_path):
    root = branches(tmp_path)
    with driver.ScopedDiskSampler(root) as sampler:
        sampler.end = driver.time.monotonic() + 30
        sampler.visited = 0
        ledger = {}
        key = (root.stat().st_dev, 123)
        sampler.merge(ledger, key, (4096, 1, stat.S_IFREG))
        with pytest.raises(driver._DiskChurn): sampler.merge(ledger, key, (8192, 2, stat.S_IFREG))
        ledger = {key: (4096, 1, stat.S_IFDIR)}
        with pytest.raises(driver.ObservationUnavailable): sampler.merge(ledger, key, (4096, 1, stat.S_IFDIR))


def test_two_actual_absences_in_same_unmeasurable_directory_still_stop(tmp_path, monkeypatch):
    root = tmp_path / 'scope'; root.mkdir()
    (root / 'ephemeral0').write_bytes(b'x')
    native = driver.os.stat
    fired = []
    def churn(name, *args, **kwargs):
        if str(name).startswith('ephemeral') and kwargs.get('dir_fd') is not None:
            path = root / name
            if path.exists():
                path.unlink(); fired.append(1)
                (root / ('ephemeral' + str(len(fired)))).write_bytes(b'x')
        return native(name, *args, **kwargs)
    monkeypatch.setattr(driver.os, 'stat', churn)
    monkeypatch.setattr(driver.os, 'supports_dir_fd', driver.os.supports_dir_fd | {churn})
    with driver.ScopedDiskSampler(root) as sampler:
        with pytest.raises(driver.ObservationUnavailable) as caught: sampler.sample()
        assert sampler.last is None
    assert len(fired) == 2 and caught.value.detail['code'] == 'volatility_bound'
    assert caught.value.detail['disk_sampling']['verified_churn']['verified_absence'] == 2


def test_parent_replaced_after_child_lookup_discards_all_old_binding(tmp_path, monkeypatch):
    root = branches(tmp_path)
    native = driver.os.stat
    pin = (root / 'a').stat().st_ino
    fired = []
    def replace(name, *args, **kwargs):
        fd = kwargs.get('dir_fd')
        if name == 'victim' and fd is not None and os.fstat(fd).st_ino == pin and not fired:
            fired.append(True)
            (root / 'a').rename(root / 'saved')
            (root / 'a').mkdir(); (root / 'a/new').write_bytes(b'n' * 32768)
        return native(name, *args, **kwargs)
    monkeypatch.setattr(driver.os, 'stat', replace)
    monkeypatch.setattr(driver.os, 'supports_dir_fd', driver.os.supports_dir_fd | {replace})
    with driver.ScopedDiskSampler(root) as sampler: value = sampler.sample()
    assert fired and value['verified_churn']['verified_replacement'] == 1
    assert value['bytes'] == driver.disk_usage(root)
    assert (root / 'a/new').read_bytes() == b'n' * 32768


def test_entry_bound_shared_across_local_rescans(tmp_path, monkeypatch):
    root = branches(tmp_path)
    install_churn(root, monkeypatch, 'delete')
    with driver.ScopedDiskSampler(root) as sampler:
        sampler.MAX_ENTRIES = 4
        with pytest.raises(driver.ObservationUnavailable) as caught: sampler.sample()
        assert sampler.last is None
    assert caught.value.detail['code'] == 'observation_bound'
    assert caught.value.detail['disk_sampling']['entries_visited_total'] > 4


def test_creation_after_completed_subtree_visit_is_next_sample_boundary(tmp_path, monkeypatch):
    root = branches(tmp_path)
    native = driver.ScopedDiskSampler.walk
    finished = []
    fired = []
    def after_visit(self, fd, depth):
        result = native(self, fd, depth)
        if depth == 1:
            finished.append(os.fstat(fd).st_ino)
            if len(finished) == 2 and not fired:
                earlier = next(root / name for name in ('a', 'b') if (root / name).stat().st_ino == finished[0])
                (earlier / 'after-completion').write_bytes(b'n' * 65536)
                fired.append(True)
        return result
    monkeypatch.setattr(driver.ScopedDiskSampler, 'walk', after_visit)
    with driver.ScopedDiskSampler(root) as sampler:
        first = sampler.sample()
        second = sampler.sample()
    assert fired and first['bytes'] < second['bytes'] == driver.disk_usage(root)
    assert first['global_instant_or_window_upper_bound'] is False
    assert first['membership_window'] == 'complete_observational_enumerations_not_stable_membership'


def test_ancestor_reentry_does_not_renew_identity_rescan_budget(tmp_path, monkeypatch):
    root = branches(tmp_path)
    native = driver.ScopedDiskSampler.walk_once
    count = []
    def once(self, fd, depth):
        if depth == 0:
            count.append(1)
            if len(count) in (1, 3):
                (root / 'ephemeral').write_bytes(b'x'); (root / 'ephemeral').unlink()
                raise driver._DiskChurn('verified_metadata_change')
        return native(self, fd, depth)
    monkeypatch.setattr(driver.ScopedDiskSampler, 'walk_once', once)
    with driver.ScopedDiskSampler(root) as sampler:
        sampler.sample()
        # Same observation window, as for re-entry caused by an ancestor retry.
        with pytest.raises(driver.ObservationUnavailable) as caught: sampler.walk(sampler.fd, 0)
        assert sampler.local_rescans == 1
    assert len(count) == 3 and caught.value.detail['code'] == 'volatility_bound'
