"""Exclusive-map equivalence and bounded work, not new filesystem authority."""
import stat
import time

import pytest
from test_acquire import driver


def sampler_for(tmp_path):
    root = tmp_path / 'scope'; root.mkdir()
    sampler = driver.ScopedDiskSampler(root)
    sampler.end = time.monotonic() + 30
    sampler.visited = 0
    return sampler


def records(count, start=0):
    return {(1, n + 1): (512 * (n + 1), 123, stat.S_IFREG) for n in range(start, start + count)}


@pytest.mark.parametrize('left_size,right_size', [(0, 0), (0, 100), (100, 0), (1, 100), (100, 1), (50, 50)])
def test_exact_valid_union_matches_unchanged_reference_fold(tmp_path, left_size, right_size):
    with sampler_for(tmp_path) as sampler:
        left, right = records(left_size), records(right_size, left_size)
        expected = dict(left)
        for key, record in right.items(): sampler.merge(expected, key, record)
        actual = sampler.combine(dict(left), dict(right))
        assert actual == expected


def test_adoption_is_exclusive_map_transfer_without_record_copy(tmp_path, monkeypatch):
    with sampler_for(tmp_path) as sampler:
        child = records(100)
        def forbidden(*args): raise AssertionError('no per-record operation exists in adoption')
        monkeypatch.setattr(sampler, 'merge', forbidden)
        assert sampler.combine({}, child) is child


def test_smaller_map_only_but_all_collisions_revalidated(tmp_path, monkeypatch):
    with sampler_for(tmp_path) as sampler:
        left, right = records(2), records(100)
        right[(1, 1)] = (4096, 123, stat.S_IFREG)
        calls = []
        native = sampler.merge
        def counted(*args): calls.append(1); return native(*args)
        monkeypatch.setattr(sampler, 'merge', counted)
        actual = sampler.combine(left, right)
        assert actual is right and len(calls) == 2
        assert actual[(1, 1)][0] == 4096 and len(actual) == 100


@pytest.mark.parametrize('swap', [False, True])
@pytest.mark.parametrize('kind', ['generation', 'directory'])
def test_incompatible_generation_duplicate_directory_still_fail_both_orders(tmp_path, swap, kind):
    with sampler_for(tmp_path) as sampler:
        left, right = records(1), records(5)
        if kind == 'generation': right[(1, 1)] = (8192, 124, stat.S_IFREG)
        else: left[(1, 1)] = right[(1, 1)] = (4096, 123, stat.S_IFDIR)
        if swap: left, right = right, left
        error = driver._DiskChurn if kind == 'generation' else driver.ObservationUnavailable
        with pytest.raises(error) as caught: sampler.combine(left, right)
        if kind == 'generation': assert caught.value.origin == 'inode_generation'
        else: assert caught.value.detail['code'] == 'unsupported_type'


def test_alias_maps_fail_closed_not_self_merge(tmp_path):
    with sampler_for(tmp_path) as sampler:
        ledger = records(2)
        with pytest.raises(driver.ObservationUnavailable) as caught: sampler.combine(ledger, ledger)
        assert caught.value.detail['code'] == 'invalid_data'


@pytest.mark.parametrize('when', ['before', 'after'])
def test_even_zero_copy_adoption_respects_deadline_before_and_after(tmp_path, monkeypatch, when):
    with sampler_for(tmp_path) as sampler:
        checks = []
        native = sampler.check_bound
        def bounded():
            checks.append(1)
            if len(checks) == (1 if when == 'before' else 2): sampler.end = 0
            native()
        monkeypatch.setattr(sampler, 'check_bound', bounded)
        with pytest.raises(driver.ObservationUnavailable) as caught: sampler.combine({}, records(100))
        assert caught.value.detail['code'] == 'observation_bound'
        assert sampler.last is None


def test_late_conflict_does_not_make_partial_union_a_success(tmp_path):
    with sampler_for(tmp_path) as sampler:
        left, right = records(1), records(4)
        left[(1, 1)] = (512, 124, stat.S_IFREG)
        with pytest.raises(driver._DiskChurn): sampler.combine(left, right)
        assert sampler.last is None


def test_deep_native_inventory_moves_each_node_once_and_repeats_fresh(tmp_path, monkeypatch):
    root = tmp_path / 'deep'; root.mkdir(); leaf = root
    for n in range(20): leaf = leaf / str(n); leaf.mkdir()
    for n in range(100): (leaf / str(n)).write_bytes(b'x')
    with driver.ScopedDiskSampler(root) as sampler:
        calls = []
        native = sampler.merge
        def counted(*args): calls.append(1); return native(*args)
        monkeypatch.setattr(sampler, 'merge', counted)
        first = sampler.sample()
        assert len(calls) == first['unique_nodes_in_completed_pass'] == 121
        assert first['bytes'] == driver.disk_usage(root)
        calls.clear()
        (leaf / 'new').write_bytes(b'y' * 8192)
        second = sampler.sample()
        assert len(calls) == second['unique_nodes_in_completed_pass'] == 122
        assert second['bytes'] == driver.disk_usage(root) and second['bytes'] > first['bytes']


def test_parent_rescan_discards_adopted_largest_map_no_stale_contributions(tmp_path, monkeypatch):
    root = tmp_path / 'scope'; root.mkdir()
    (root / 'a').mkdir(); (root / 'a/large').write_bytes(b'x' * 32768)
    (root / 'a/extra').write_bytes(b'y' * 4096)
    (root / 'b').mkdir(); (root / 'b/data').write_bytes(b'z')
    foreign = tmp_path / 'foreign'; foreign.mkdir(); (foreign / 'body').write_bytes(b'preserved')
    native = driver.os.stat
    lookup = []
    def replace(name, *args, **kwargs):
        if name == 'b' and kwargs.get('dir_fd') is not None:
            lookup.append(1)
            if len(lookup) == 2:
                (root / 'b').rename(root / 'saved')
                (root / 'b').symlink_to(foreign, target_is_directory=True)
                (root / 'a/large').unlink()
        return native(name, *args, **kwargs)
    monkeypatch.setattr(driver.os, 'stat', replace)
    monkeypatch.setattr(driver.os, 'supports_dir_fd', driver.os.supports_dir_fd | {replace})
    with driver.ScopedDiskSampler(root) as sampler: value = sampler.sample()
    assert value['local_subtree_rescans'] >= 1
    assert value['bytes'] == driver.disk_usage(root)
    assert (foreign / 'body').read_bytes() == b'preserved'
