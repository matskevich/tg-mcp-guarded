"""Owned, scaled filesystem churn; no provider/Apple/production state."""
import errno
import json
import os
from types import SimpleNamespace

import pytest
from test_acquire import driver


def tree(tmp_path):
    root=tmp_path/'scope';root.mkdir();(root/'kept').write_bytes(b'x'*8192)
    return root


def test_allocated_blocks_match_installed_du_hardlinks_sparse_and_symlinks(tmp_path):
    root=tree(tmp_path);os.link(root/'kept',root/'hard')
    with (root/'sparse').open('wb') as f:f.seek(1024**2);f.write(b'x')
    (root/'dir').mkdir();(root/'dir/f').write_bytes(b'y')
    foreign=tmp_path/'outside';foreign.write_bytes(b'z'*16384)
    (root/'symlink').symlink_to(foreign);os.mkfifo(root/'pipe')
    before=foreign.read_bytes()
    with driver.ScopedDiskSampler(root) as s:
        assert not os.get_inheritable(s.fd)
        value=s.sample()
    assert value['bytes']==driver.disk_usage(root)  # real installed du, stable fixture only
    assert foreign.read_bytes()==before and value['not_atomic_snapshot_or_quota']
    assert value['unique_nodes_in_completed_pass']==7  # hard link counted once


@pytest.mark.parametrize('operation',['delete','rename','create'])
def test_real_single_owned_churn_discards_whole_partial_pass_then_fresh(tmp_path,monkeypatch,operation):
    root=tree(tmp_path);(root/'victim').write_bytes(b'v'*4096)
    original=driver.os.stat;fired=[]
    def change(path,*a,**kw):
        if path=='victim' and 'dir_fd' in kw and not fired:
            fired.append(True)
            if operation=='rename':(root/'victim').rename(root/'renamed')
            else:(root/'victim').unlink()
            if operation=='create':(root/'created').write_bytes(b'c'*12288)
        return original(path,*a,**kw)
    monkeypatch.setattr(driver.os,'stat',change)
    # Capability set refers to the native function, preserve capability inquiry.
    monkeypatch.setattr(driver.os,'supports_dir_fd',driver.os.supports_dir_fd|{change})
    with driver.ScopedDiskSampler(root) as s: result=s.sample()
    assert fired and result['passes']==2 and result['verified_churn']['verified_absence']==1
    assert result['bytes']==driver.disk_usage(root)
    assert result['unique_nodes_in_completed_pass']==(3 if operation in ('rename','create') else 2)


def test_real_replacement_during_lookup_requires_fresh_pass(tmp_path,monkeypatch):
    root=tree(tmp_path);(root/'victim').write_bytes(b'old')
    native=driver.os.stat;calls=[]
    def swap(path,*a,**kw):
        result=native(path,*a,**kw)
        if path=='victim' and kw.get('dir_fd') is not None and not calls:
            calls.append(True);(root/'victim').rename(root/'saved');(root/'new').write_bytes(b'new'*4096);(root/'new').rename(root/'victim')
        return result
    monkeypatch.setattr(driver.os,'stat',swap);monkeypatch.setattr(driver.os,'supports_dir_fd',driver.os.supports_dir_fd|{swap})
    with driver.ScopedDiskSampler(root) as s:r=s.sample()
    assert r['passes']==2 and r['verified_churn']['verified_replacement']==1
    assert r['bytes']==driver.disk_usage(root)


def test_same_inode_after_bare_enoent_is_unknown_not_retry(tmp_path,monkeypatch):
    root=tree(tmp_path);native=driver.os.stat;calls=[]
    def uncertain(path,*a,**kw):
        if path=='kept' and not calls:calls.append(True);raise FileNotFoundError(errno.ENOENT,'not-logged')
        return native(path,*a,**kw)
    monkeypatch.setattr(driver.os,'stat',uncertain);monkeypatch.setattr(driver.os,'supports_dir_fd',driver.os.supports_dir_fd|{uncertain})
    with driver.ScopedDiskSampler(root) as s:
        with pytest.raises(driver.ObservationUnavailable) as caught:s.sample()
        assert s.last is None
    assert caught.value.detail['code']=='ambiguous_absence'


@pytest.mark.parametrize('fault',[errno.EACCES,errno.EIO,errno.ESTALE])
def test_unknown_permission_io_not_churn_and_no_partial_acceptance(tmp_path,monkeypatch,fault):
    root=tree(tmp_path);native=driver.os.stat;calls=[]
    def fail(path,*a,**kw):
        if path=='kept':calls.append(1);raise OSError(fault,'secret','/not-exported')
        return native(path,*a,**kw)
    monkeypatch.setattr(driver.os,'stat',fail);monkeypatch.setattr(driver.os,'supports_dir_fd',driver.os.supports_dir_fd|{fail})
    with driver.ScopedDiskSampler(root) as s:
        with pytest.raises(driver.ObservationUnavailable) as caught:s.sample()
        assert s.last is None
    assert calls==[1] and caught.value.detail['errno']==fault
    assert 'secret' not in json.dumps(caught.value.detail)


@pytest.mark.parametrize('action',['delete','replace','symlink','chmod'])
def test_root_change_never_resampled_or_rebound(tmp_path,action):
    root=tree(tmp_path)
    with driver.ScopedDiskSampler(root) as s:
        oldfd=s.fd;root.rename(tmp_path/'old')
        if action=='replace':root.mkdir()
        elif action=='symlink':root.symlink_to(tmp_path/'old',target_is_directory=True)
        elif action=='chmod':(tmp_path/'old').rename(root);root.chmod(0)
        try:
            with pytest.raises(driver.ObservationUnavailable) as caught:s.sample()
            assert caught.value.detail['stage']=='disk_root' and s.last is None
        finally:
            if action=='chmod':root.chmod(0o700)
    with pytest.raises(OSError):os.fstat(oldfd)


def test_root_symlink_and_wrong_owner_and_unsupported_platform_stop(tmp_path,monkeypatch):
    root=tree(tmp_path);link=tmp_path/'link';link.symlink_to(root,target_is_directory=True)
    with pytest.raises(driver.ObservationUnavailable):driver.ScopedDiskSampler(link)
    monkeypatch.setattr(driver.os,'geteuid',lambda:root.stat().st_uid+1)
    with pytest.raises(driver.ObservationUnavailable):driver.ScopedDiskSampler(root)


def test_second_verified_churn_stops_in_same_directory_visit_bound(tmp_path,monkeypatch):
    root=tree(tmp_path);native=driver.ScopedDiskSampler.walk_once;calls=[]
    def churn(self,fd,depth):
        if depth==0:
            (root/'ephemeral').write_bytes(b'x');(root/'ephemeral').unlink();calls.append(1)
            raise driver._DiskChurn('verified_absence')
        return native(self,fd,depth)
    monkeypatch.setattr(driver.ScopedDiskSampler,'walk_once',churn)
    with driver.ScopedDiskSampler(root) as s:
        with pytest.raises(driver.ObservationUnavailable) as caught:s.sample()
        assert s.last is None
    assert len(calls)==2 and caught.value.detail['code']=='volatility_bound'


@pytest.mark.parametrize('bound',['time','entries','depth'])
def test_observation_bounds_stop_without_cached_value(tmp_path,monkeypatch,bound):
    root=tree(tmp_path);(root/'d').mkdir()
    with driver.ScopedDiskSampler(root) as s:
        if bound=='entries':monkeypatch.setattr(s,'MAX_ENTRIES',0)
        elif bound=='depth':monkeypatch.setattr(s,'MAX_DEPTH',0)
        else:
            clock=iter([0,31]);monkeypatch.setattr(driver.time,'monotonic',lambda:next(clock,31))
        with pytest.raises(driver.ObservationUnavailable) as caught:s.sample()
        assert s.last is None
    assert caught.value.detail['code']=='observation_bound'


def test_crossdevice_invalid_blocks_and_unknown_type_never_size_fallback(tmp_path):
    root=tree(tmp_path)
    with driver.ScopedDiskSampler(root) as s:
        actual=(root/'kept').stat();fields={name:getattr(actual,name) for name in ['st_dev','st_ino','st_blocks','st_size','st_ctime_ns','st_mode']}
        for update,code in [({'st_dev':actual.st_dev+1},'cross_device'),({'st_blocks':None},'invalid_data'),({'st_blocks':-1},'invalid_data'),({'st_mode':0},'unsupported_type')]:
            with pytest.raises(driver.ObservationUnavailable) as caught:s.validate(SimpleNamespace(**(fields|update)))
            assert caught.value.detail['code']==code


def test_every_sample_reads_new_blocks_no_cached_success(tmp_path):
    root=tree(tmp_path)
    with driver.ScopedDiskSampler(root) as s:
        first=s.sample();(root/'later').write_bytes(b'x'*16384);second=s.sample()
        assert second['bytes']>first['bytes'] and second['bytes']==driver.disk_usage(root)
        root.rename(tmp_path/'moved')
        with pytest.raises(driver.ObservationUnavailable):s.sample()
        assert s.last is second  # history only; never returned as fallback on failed current sample



def test_root_replaced_during_failed_entry_lookup_stops_not_fresh_binding(tmp_path,monkeypatch):
    root=tree(tmp_path);native=driver.os.stat;fired=[]
    def replace(path,*a,**kw):
        if path=='kept' and not fired:
            fired.append(True);root.rename(tmp_path/'old');root.mkdir();(root/'foreign').write_bytes(b'preserve')
            raise FileNotFoundError(errno.ENOENT,'not-logged')
        return native(path,*a,**kw)
    monkeypatch.setattr(driver.os,'stat',replace);monkeypatch.setattr(driver.os,'supports_dir_fd',driver.os.supports_dir_fd|{replace})
    with driver.ScopedDiskSampler(root) as s:
        with pytest.raises(driver.ObservationUnavailable) as caught:s.sample()
        assert s.last is None
    assert caught.value.detail['stage']=='disk_root' and (root/'foreign').read_bytes()==b'preserve'


def test_directory_replaced_by_symlink_is_not_followed(tmp_path,monkeypatch):
    root=tree(tmp_path);(root/'dir').mkdir();(root/'dir/file').write_bytes(b'owned')
    foreign=tmp_path/'foreign';foreign.mkdir();(foreign/'body').write_bytes(b'unchanged'*4096)
    native=driver.os.open;fired=[]
    def replace(path,*a,**kw):
        if path=='dir' and 'dir_fd' in kw and not fired:
            fired.append(True);(root/'dir').rename(root/'saved');(root/'dir').symlink_to(foreign,target_is_directory=True)
        return native(path,*a,**kw)
    monkeypatch.setattr(driver.os,'open',replace);monkeypatch.setattr(driver.os,'supports_dir_fd',driver.os.supports_dir_fd|{replace})
    with driver.ScopedDiskSampler(root) as s:result=s.sample()
    assert result['passes']==2 and result['bytes']==driver.disk_usage(root)
    assert (foreign/'body').read_bytes()==b'unchanged'*4096


@pytest.mark.parametrize('fault',[errno.EACCES,errno.EIO])
def test_descendant_open_error_not_blanket_enoent_retry(tmp_path,monkeypatch,fault):
    root=tree(tmp_path);(root/'dir').mkdir();native=driver.os.open;calls=[]
    def fail(path,*a,**kw):
        if path=='dir':calls.append(1);raise OSError(fault,'not-exported')
        return native(path,*a,**kw)
    monkeypatch.setattr(driver.os,'open',fail);monkeypatch.setattr(driver.os,'supports_dir_fd',driver.os.supports_dir_fd|{fail})
    with driver.ScopedDiskSampler(root) as s, pytest.raises(driver.ObservationUnavailable) as caught:
        s.sample()
    assert calls==[1] and caught.value.detail['errno']==fault


def test_known_root_replacement_does_not_overwrite_replacement_receipt(tmp_path,monkeypatch,capsys):
    import subprocess
    import sys
    root=tree(tmp_path);workspace=root/'work';workspace.mkdir();original=subprocess.Popen;owned=[]
    def launch(argv,**kw):
        c=original([sys.executable,'-c','import time; time.sleep(20)'],**kw);owned.append(c);return c
    monkeypatch.setattr(driver.subprocess,'Popen',launch);monkeypatch.setattr(driver,'process_usage',lambda *a:1);monkeypatch.setattr(driver,'volume_usage',lambda *a:4*1024**3)
    def replace(*a):
        root.rename(tmp_path/'old');root.mkdir();(root/'work').mkdir();(root/'work/ipc.receipt.json').write_bytes(b'foreign-preserve')
        raise driver.ObservationUnavailable('disk_root',code='root_changed')
    monkeypatch.setattr(driver,'disk_usage',replace)
    with pytest.raises(ValueError,match='bounded_phase_failed'):
        driver.bounded_run([],workspace,workspace,'ipc',5*1024**3,disk_root=root,disk_limit=8*1024**3)
    assert all(c.poll() is not None for c in owned)
    assert (root/'work/ipc.receipt.json').read_bytes()==b'foreign-preserve'
    line=capsys.readouterr().out
    r=json.loads(line.removeprefix('RESOURCE_OBSERVATION_FAILURE '));assert r['persistence']=='unavailable_root_binding'


def test_metadata_change_is_diagnostic_not_atomic_snapshot_claim(tmp_path,monkeypatch):
    root=tree(tmp_path);native=driver.os.stat;fired=[]
    def create(path,*a,**kw):
        if path=='kept' and not fired:fired.append(True);(root/'created_after_enumeration').write_bytes(b'new'*8192)
        return native(path,*a,**kw)
    monkeypatch.setattr(driver.os,'stat',create);monkeypatch.setattr(driver.os,'supports_dir_fd',driver.os.supports_dir_fd|{create})
    with driver.ScopedDiskSampler(root) as s:
        first=s.sample();second=s.sample()
    assert first['metadata_changes_observed']>=1 and first['not_atomic_snapshot_or_quota']
    assert second['bytes']==driver.disk_usage(root) and second['bytes']>=first['bytes']


def test_unsupported_descriptor_platform_has_no_legacy_fallback(tmp_path,monkeypatch):
    root=tree(tmp_path);monkeypatch.setattr(driver.os,'supports_fd',set())
    with pytest.raises(driver.ObservationUnavailable) as caught:driver.ScopedDiskSampler(root)
    assert caught.value.detail['stage']=='disk_root' and caught.value.detail['code']=='unsupported_type'


def test_enrolled_sample_never_calls_du_or_uses_cached_zero(tmp_path,monkeypatch):
    root=tree(tmp_path)
    def forbidden(*a):raise AssertionError('no legacy fallback')
    monkeypatch.setattr(driver,'resource_command',forbidden)
    with driver.ScopedDiskSampler(root) as s:assert driver.disk_usage(root,s)>0


@pytest.mark.parametrize('kind,reason',[('disk','scoped_total_disk_budget_reached'),('cache','dependency_cache_byte_budget_reached'),('memory','measured_family_plus_simulator_helpers_exceeds_budget'),('reserve','disk_reserve_reached'),('time','phase_time_limit')])
def test_exact_configured_thresholds_still_stop_owned_fixture(tmp_path,monkeypatch,kind,reason):
    import subprocess
    import sys
    root=tree(tmp_path);work=tmp_path/'work';work.mkdir();original=subprocess.Popen;owned=[];clock=[0.0]
    def launch(argv,**kwargs):
        at=argv.index('/usr/bin/sandbox-exec');c=original(argv[:at]+[sys.executable,'-c','import time; time.sleep(20)'],**kwargs);owned.append(c);return c
    monkeypatch.setattr(driver.subprocess,'Popen',launch)
    def usage(*a):
        if kind=='time':clock[0]=3601.0
        return 5*1024**3+1 if kind=='memory' else 1
    monkeypatch.setattr(driver,'process_usage',usage)
    monkeypatch.setattr(driver,'volume_usage',lambda *a:2*1024**3-1 if kind=='reserve' else 4*1024**3)
    native_disk=driver.disk_usage
    monkeypatch.setattr(driver,'disk_usage',lambda root,s:8*1024**3+1 if kind=='disk' else native_disk(root,s))
    monkeypatch.setattr(driver,'cache_usage',lambda *a:3*1024**3+1 if kind=='cache' else 0)
    if kind=='time':monkeypatch.setattr(driver.time,'monotonic',lambda:clock[0])
    with pytest.raises(ValueError,match='bounded_phase_failed'):
        driver.bounded_run([],work,work,'fixture',5*1024**3,seconds=3600,disk_root=root,disk_limit=8*1024**3,cache_limit=3*1024**3,file_limit=536870912)
    r=json.loads((work/'fixture.receipt.json').read_text());assert r['stop_reason']==reason and r['exit']!=0
    assert all(c.poll() is not None for c in owned) and 'resource_observation' not in r
    assert r['per_file_kernel_limit_bytes']==536870912 and r['scoped_disk_limit_bytes']==8589934592
