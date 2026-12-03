"""Deterministic observer failures; owned synthetic processes only, no Apple/network."""
import errno
import json
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest
from test_acquire import driver


def synthetic_command(monkeypatch, code):
    original = subprocess.Popen
    def launch(argv, **kwargs):
        assert argv[0] in ('/bin/ps', '/usr/bin/du')
        assert kwargs['env'].get('HOME') == os.environ.get('HOME')
        return original([sys.executable, '-c', code], **kwargs)
    monkeypatch.setattr(driver.subprocess, 'Popen', launch)


@pytest.mark.parametrize('which', ['ps','du'])
def test_owned_fixed_capture_success_and_locale(monkeypatch, which):
    synthetic_command(monkeypatch, "import os; assert os.environ['LC_ALL']=='C'; print('10 1 4 fixture')")
    assert driver.resource_command(which, '/not-logged') == '10 1 4 fixture\n'


def test_command_failure_classifies_without_copying_private_diagnostics(monkeypatch):
    synthetic_command(monkeypatch, "import sys; sys.stderr.write('/private/secret: Permission denied\\n::error::injected token=hidden'); sys.exit(7)")
    with pytest.raises(driver.ObservationUnavailable) as caught: driver.resource_command('du','/private/secret')
    d=caught.value.detail
    assert d['stage']=='du_capture' and d['code']=='permission_denied' and d['command_exit']==7
    assert d['capture']['stderr']>0
    assert not any(word in json.dumps(d) for word in ('secret','private','hidden','::error','injected'))
    assert len(str(caught.value).splitlines())==1


@pytest.mark.parametrize('stream', ['stdout','stderr'])
def test_capture_bounds_stop_instead_of_truncating_into_valid_sample(monkeypatch, stream):
    limit=1024**2 if stream=='stdout' else 4096
    synthetic_command(monkeypatch, f"import sys; sys.{stream}.write('x'*{limit+1})")
    with pytest.raises(driver.ObservationUnavailable) as caught: driver.resource_command('ps')
    assert caught.value.detail['code']=='output_bound'
    assert caught.value.detail['capture'][stream]>limit


def test_capture_invalid_utf8_is_not_empty(monkeypatch):
    synthetic_command(monkeypatch, "import sys; sys.stdout.buffer.write(b'\\xff')")
    with pytest.raises(driver.ObservationUnavailable) as caught: driver.resource_command('ps')
    assert caught.value.detail['exception_class']=='UnicodeDecodeError'


def test_capture_timeout_kills_only_owned_fixed_child(monkeypatch):
    synthetic_command(monkeypatch, 'import time; time.sleep(20)')
    times=iter([0,31]);monkeypatch.setattr(driver.time,'monotonic',lambda:next(times,31))
    with pytest.raises(driver.ObservationUnavailable) as caught:driver.resource_command('ps')
    assert caught.value.detail['code']=='timeout'


def test_capture_spawn_errno_no_error_message_leak(monkeypatch):
    def fail(*a,**k):raise PermissionError(errno.EACCES,'token=hidden','/private/path')
    monkeypatch.setattr(driver.subprocess,'Popen',fail)
    with pytest.raises(driver.ObservationUnavailable) as caught:driver.resource_command('ps')
    assert caught.value.detail['errno']==errno.EACCES
    assert 'hidden' not in str(caught.value) and '/private' not in str(caught.value)


@pytest.mark.parametrize('row', ['', '10 1', '10 x 4 p', '10 1 -4 p', '10 1 1.5 p',
                                    '10 1 4 p\n10 1 5 p', '11 1 4 unrelated'])
def test_ps_parse_missing_malformed_root_denies(monkeypatch,row):
    monkeypatch.setattr(driver,'resource_command',lambda *a:row)
    with pytest.raises(driver.ObservationUnavailable) as caught:driver.process_usage(10,set())
    assert caught.value.detail['stage']=='ps_parse'


def test_exited_descendant_excluded_but_current_root_and_shared_helpers_count(monkeypatch):
    monkeypatch.setattr(driver,'resource_command',lambda *a:'10 1 4 root\n20 1 9 CoreSimulator')
    known={10,11}
    assert driver.process_usage(10,known)==13*1024
    assert known=={10,11}  # no expired-PID implies permission or unknown clearing


@pytest.mark.parametrize('value', ['', 'nope path','-1 path','1 path\n2 path','1'])
def test_du_parse_not_zero_or_partial(monkeypatch,value):
    monkeypatch.setattr(driver,'resource_command',lambda *a:value)
    with pytest.raises(driver.ObservationUnavailable) as caught:driver.disk_usage('/not-logged')
    assert caught.value.detail['stage']=='du_parse'


def test_du_normal_sample(monkeypatch):
    monkeypatch.setattr(driver,'resource_command',lambda *a:'123 /path with spaces\n')
    assert driver.disk_usage('/not-logged')==123*1024


@pytest.mark.parametrize('fs',[SimpleNamespace(f_bavail=-1,f_frsize=4096),SimpleNamespace(f_bavail=True,f_frsize=4096),SimpleNamespace(f_bavail=4,f_frsize=0)])
def test_invalid_statvfs_stops(monkeypatch,fs):
    monkeypatch.setattr(driver.os,'statvfs',lambda *a:fs)
    with pytest.raises(driver.ObservationUnavailable) as caught:driver.volume_usage('/not-logged')
    assert caught.value.detail['stage']=='statvfs'


def test_statvfs_errno_retained_not_message(monkeypatch):
    def fail(*a):raise OSError(errno.EIO,'private')
    monkeypatch.setattr(driver.os,'statvfs',fail)
    with pytest.raises(driver.ObservationUnavailable) as caught:driver.volume_usage('/not-logged')
    assert caught.value.detail['errno']==errno.EIO and 'private' not in str(caught.value)


def test_cache_actual_empty_then_current_nested_bytes_and_symlink_not_followed(tmp_path):
    assert driver.cache_usage(tmp_path)==0  # measured existing empty tree, no fallback
    (tmp_path/'a').mkdir();(tmp_path/'a/f').write_bytes(b'abc');(tmp_path/'link').symlink_to(tmp_path/'a')
    assert driver.cache_usage(tmp_path)==3


def test_missing_cache_is_unavailable_not_empty(tmp_path):
    with pytest.raises(driver.ObservationUnavailable) as caught:driver.cache_usage(tmp_path/'missing')
    assert caught.value.detail['stage']=='cache_scan' and caught.value.detail['errno']==errno.ENOENT


@pytest.mark.parametrize('stage',['cache_scan','cache_stat'])
def test_cache_disappearance_in_scan_or_stat_preserves_unavailable(tmp_path,monkeypatch,stage):
    class Entry:
        def stat(self,**kwargs):raise FileNotFoundError(errno.ENOENT,'not-logged')
    class Scan:
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def __iter__(self):
            if stage=='cache_scan':raise FileNotFoundError(errno.ENOENT,'not-logged')
            return iter([Entry()])
    monkeypatch.setattr(driver.os,'scandir',lambda *_:Scan())
    with pytest.raises(driver.ObservationUnavailable) as caught:driver.cache_usage(tmp_path)
    assert caught.value.detail['stage']==stage and caught.value.detail['errno']==errno.ENOENT


def test_cache_observation_deadline_still_stops(tmp_path,monkeypatch):
    (tmp_path/'x').touch();clock=iter([0,31]);monkeypatch.setattr(driver.time,'monotonic',lambda:next(clock,31))
    with pytest.raises(driver.ObservationUnavailable) as caught:driver.cache_usage(tmp_path)
    assert caught.value.detail['code']=='observation_bound'


@pytest.mark.parametrize('stage',['ps_capture','ps_parse','statvfs','du_capture','du_parse','cache_scan','cache_stat'])
def test_bounded_fixture_failure_still_stops_owned_group_and_exports_only_typed_fields(tmp_path,monkeypatch,stage):
    original=subprocess.Popen;owned=[]
    def launch(argv,**kwargs):
        child=original([sys.executable,'-c','import time; time.sleep(20)'],**kwargs);owned.append(child);return child
    monkeypatch.setattr(driver.subprocess,'Popen',launch)
    monkeypatch.setattr(driver,'process_usage',lambda *a:1)
    monkeypatch.setattr(driver,'volume_usage',lambda *a:4*1024**3)
    monkeypatch.setattr(driver,'disk_usage',lambda *a:1)
    monkeypatch.setattr(driver,'cache_usage',lambda *a:1)
    target={'ps_capture':'process_usage','ps_parse':'process_usage','statvfs':'volume_usage','du_capture':'disk_usage','du_parse':'disk_usage','cache_scan':'cache_usage','cache_stat':'cache_usage'}[stage]
    def fail(*a):raise driver.ObservationUnavailable(stage,FileNotFoundError(errno.ENOENT,'secret','/private'),code='unavailable')
    monkeypatch.setattr(driver,target,fail)
    with pytest.raises(ValueError,match='bounded_phase_failed'):
        driver.bounded_run([],tmp_path,tmp_path,'ipc',1024**3,disk_limit=8*1024**3,cache_limit=3*1024**3,file_limit=512*1024**2)
    r=json.loads((tmp_path/'ipc.receipt.json').read_text());assert r['stop_reason']=='resource_observation_unavailable'
    assert r['resource_observation']['stage']==stage and r['resource_observation']['errno']==errno.ENOENT
    assert all(c.poll() is not None for c in owned) and all(c.pid!=os.getpid() for c in owned)
    assert 'secret' not in json.dumps(r) and '/private' not in json.dumps(r)
    assert r['per_file_kernel_limit_bytes']==536870912 and r['scoped_disk_limit_bytes']==8589934592


def test_bounded_success_retains_real_samples_and_existing_caps(tmp_path,monkeypatch):
    original=subprocess.Popen
    monkeypatch.setattr(driver.subprocess,'Popen',lambda argv,**kw:original([sys.executable,'-c','import time; time.sleep(.3)'],**kw))
    monkeypatch.setattr(driver,'process_usage',lambda *a:1234)
    monkeypatch.setattr(driver,'volume_usage',lambda *a:4*1024**3)
    monkeypatch.setattr(driver,'disk_usage',lambda *a:10)
    seen=[]
    def scan(root):seen.append(root);return 0
    monkeypatch.setattr(driver,'cache_usage',scan)
    r=driver.bounded_run([],tmp_path,tmp_path,'fixture',1024**3,disk_limit=8*1024**3,cache_limit=3*1024**3,file_limit=536870912)
    assert r['exit']==0 and r['stop_reason'] is None and r['family_and_helper_rss_peak_bytes']==1234
    assert 'resource_observation' not in r and seen and seen[0].is_dir()


@pytest.mark.parametrize('message,code',[('No such file or directory','missing_entry'),('Operation not permitted','not_permitted'),('other /private/secret ::warning::payload','command_failed')])
def test_du_fixed_failure_codes_without_raw_tail(monkeypatch,message,code):
    synthetic_command(monkeypatch, 'import sys; sys.stderr.write('+repr(message)+'); sys.exit(1)')
    with pytest.raises(driver.ObservationUnavailable) as caught:driver.resource_command('du','/not-logged')
    assert caught.value.detail['code']==code and caught.value.detail['command_exit']==1
    assert message not in json.dumps(caught.value.detail)


def test_zero_kernel_pid_is_valid_but_missing_owned_root_is_not(monkeypatch):
    monkeypatch.setattr(driver,'resource_command',lambda *a:'0 0 999 kernel_task\n10 0 7 fixture')
    assert driver.process_usage(10,set())==7*1024


@pytest.mark.parametrize('kind,reason',[('memory','measured_family_plus_simulator_helpers_exceeds_budget'),('disk','scoped_total_disk_budget_reached'),('cache','dependency_cache_byte_budget_reached'),('reserve','disk_reserve_reached'),('time','phase_time_limit')])
def test_known_limit_still_stops_with_original_reason_not_unavailable(tmp_path,monkeypatch,kind,reason):
    original=subprocess.Popen
    monkeypatch.setattr(driver.subprocess,'Popen',lambda argv,**kw:original([sys.executable,'-c','import time; time.sleep(20)'],**kw))
    monkeypatch.setattr(driver,'process_usage',lambda *a:200 if kind=='memory' else 1)
    monkeypatch.setattr(driver,'volume_usage',lambda *a:1 if kind=='reserve' else 4*1024**3)
    monkeypatch.setattr(driver,'disk_usage',lambda *a:200 if kind=='disk' else 1)
    monkeypatch.setattr(driver,'cache_usage',lambda *a:200 if kind=='cache' else 1)
    with pytest.raises(ValueError,match='bounded_phase_failed'):
        driver.bounded_run([],tmp_path,tmp_path,'fixture',100,seconds=-1 if kind=='time' else 30,disk_limit=100,cache_limit=100)
    r=json.loads((tmp_path/'fixture.receipt.json').read_text())
    assert r['stop_reason']==reason and r['exit']!=0 and 'resource_observation' not in r
