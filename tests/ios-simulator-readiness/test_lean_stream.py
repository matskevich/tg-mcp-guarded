"""Scaled full-stream fixtures with installed zstd; no real Lean/download/Bazel."""
import hashlib
import importlib.util
import io
import json
import subprocess
import tarfile
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_acquire import driver

SPEC=importlib.util.spec_from_file_location('lean_fixture_module',Path(__file__).with_name('lean_stream.py'))
lean=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(lean)


def payload(extra=(), *, no_end=False):
    raw=io.BytesIO()
    with tarfile.open(fileobj=raw,mode='w',format=tarfile.PAX_FORMAT) as tar:
        for name,data,kind in [('test-root',b'',tarfile.DIRTYPE),
                               ('test-root/bin/lean',b'NEVER EXECUTE THIS PREFIX',tarfile.REGTYPE),
                               *extra]:
            info=tarfile.TarInfo(name);info.type=kind;info.mode=0o755 if name.endswith('/lean') or kind==tarfile.DIRTYPE else 0o644
            if kind in (tarfile.SYMTYPE,tarfile.LNKTYPE):info.linkname='../../foreign'
            if kind==tarfile.REGTYPE:info.size=len(data)
            tar.addfile(info,io.BytesIO(data) if kind==tarfile.REGTYPE else None)
    data=raw.getvalue()
    if no_end:data=data[:1024+512]  # remove the tar termination/padding, keep initial entries
    return subprocess.check_output(['/usr/bin/zstd','-q','-c'],input=data)


def extract(tmp_path,data,**kwargs):
    build=tmp_path/'original.BUILD';build.write_text('exports_files(["bin/lean"])\n')
    opts={'expected_size':len(data),'expected_sha':hashlib.sha256(data).hexdigest(),'root_name':'test-root',
          'member_limit':128,'total_limit':1024,'reserve':0,'decoder':'/usr/bin/zstd'}
    opts.update(kwargs)
    return lean.extract_verified(io.BytesIO(data),tmp_path/'published',build,**opts)


def check_no_publication(tmp_path):
    assert not (tmp_path/'published').exists()
    assert not any(t.name=='lean-owned-stream-pipe' and t.is_alive() for t in threading.enumerate())


def test_full_tree_eof_digest_decoder_and_atomic_certificate(tmp_path):
    data=payload([('test-root/lib/kept.asset',b'all retained',tarfile.REGTYPE)])
    binding=extract(tmp_path,data)
    root=Path(binding['path']);record=json.loads((root/lean.CERT).read_text())
    assert record['full_EOF_hash_decoder_verified'] and record['decoder_exit']==0
    assert (root/'lib/kept.asset').read_bytes()==b'all retained'
    assert (root/'bin/lean').read_bytes()==b'NEVER EXECUTE THIS PREFIX'
    assert not root.with_name('published.pending').exists()
    flags=lean.verify_binding(binding,expected_size=len(data),expected_sha=hashlib.sha256(data).hexdigest(),
                              build_sha=lean.digest(tmp_path/'original.BUILD'),expected_root='test-root')
    assert flags==['--override_repository=+http_archive+lean_toolchain='+str(root)]
    (root/'lib/kept.asset').write_text('tampered')
    with pytest.raises(ValueError):lean.verify_binding(binding,expected_size=len(data),
        expected_sha=hashlib.sha256(data).hexdigest(),build_sha=lean.digest(tmp_path/'original.BUILD'),expected_root='test-root')


@pytest.mark.parametrize('bad', ['hash','truncated','extra_frame','invalid_decoder','missing_end','wire_bound'])
def test_full_input_failure_never_publishes(tmp_path,bad):
    original=payload();data=original;opts={}
    if bad=='hash':opts['expected_sha']='0'*64
    elif bad=='truncated':data=data[:-8];opts['expected_size']=len(original)
    elif bad=='extra_frame':data+=subprocess.check_output(['/usr/bin/zstd','-q','-c'],input=b'evil trailing data')
    elif bad=='invalid_decoder':data=b'not-zstd'
    elif bad=='missing_end':data=payload(no_end=True)
    elif bad=='wire_bound':opts['expected_size']=len(data)-1
    with pytest.raises((ValueError,tarfile.TarError,EOFError,OSError)):
        extract(tmp_path,data,**opts)
    check_no_publication(tmp_path)


@pytest.mark.parametrize('name,kind', [('test-root/../../outside',tarfile.REGTYPE),
    ('/test-root/absolute',tarfile.REGTYPE),('other-root/file',tarfile.REGTYPE),
    ('test-root/a\\b',tarfile.REGTYPE),('test-root/link',tarfile.SYMTYPE),
    ('test-root/hard',tarfile.LNKTYPE),('test-root/device',tarfile.CHRTYPE),
    ('test-root/pipe',tarfile.FIFOTYPE),('test-root/BUILD.bazel',tarfile.REGTYPE)])
def test_paths_types_links_and_metadata_conflict_fail_closed(tmp_path,name,kind):
    with pytest.raises((ValueError,tarfile.TarError,OSError)):
        extract(tmp_path,payload([(name,b'x',kind)]))
    check_no_publication(tmp_path)
    assert not (tmp_path/'outside').exists()


@pytest.mark.parametrize('names',[('same','same'),('A','a'),('é','e\u0301')])
def test_unicode_and_duplicate_member_never_overwrite(tmp_path,names):
    with pytest.raises(ValueError,match='duplicate'):
        extract(tmp_path,payload([('test-root/'+n,b'bytes',tarfile.REGTYPE) for n in names]))
    check_no_publication(tmp_path)


@pytest.mark.parametrize('kind',['member','aggregate','deadline','reserve'])
def test_scaled_real_file_and_aggregate_controls_not_bypassed(tmp_path,kind):
    opts={};extra=[('test-root/required',b'x'*64,tarfile.REGTYPE)]
    if kind=='member':opts['member_limit']=32
    if kind=='aggregate':opts['total_limit']=40
    if kind=='deadline':opts['deadline']=0
    if kind=='reserve':opts['reserve']=2**63
    with pytest.raises((ValueError,tarfile.TarError,OSError)):extract(tmp_path,payload(extra),**opts)
    check_no_publication(tmp_path)


def test_unverified_prefix_not_published_or_executed_when_stream_read_fails(tmp_path):
    class Failure(io.BytesIO):
        def read(self,n):raise OSError('synthetic source outage')
    build=tmp_path/'build';build.write_text('synthetic')
    with pytest.raises((ValueError,tarfile.TarError,OSError)):
        lean.extract_verified(Failure(),tmp_path/'published',build,expected_size=99,expected_sha='0'*64,
            root_name='test-root',reserve=0,decoder='/usr/bin/zstd')
    check_no_publication(tmp_path)


def test_rename_crash_and_existing_unknown_state_do_not_overwrite(tmp_path,monkeypatch):
    original=lean.os.rename
    def fail(*_):raise OSError('synthetic publication crash')
    monkeypatch.setattr(lean.os,'rename',fail)
    with pytest.raises(OSError):extract(tmp_path,payload())
    assert (tmp_path/'published.pending').is_dir()
    check_no_publication(tmp_path)
    monkeypatch.setattr(lean.os,'rename',original)
    with pytest.raises(ValueError,match='requires_reconciliation'):extract(tmp_path,payload())


def test_manifest_override_same_fetch_and_all_denyall_phases(tmp_path,monkeypatch):
    data=payload();binding=extract(tmp_path,data)
    old=Path(binding['path']);new=tmp_path/'verified-lean';old.rename(new);binding['path']=str(new)
    def verify(value):return lean.verify_binding(value,expected_size=len(data),
        expected_sha=hashlib.sha256(data).hexdigest(),build_sha=lean.digest(tmp_path/'original.BUILD'),expected_root='test-root')
    monkeypatch.setattr(driver,'lean_helper',lambda:SimpleNamespace(verify_binding=verify))
    m={'workspace':str(tmp_path),'report':{'bazel':'existing-bazel-not-executed','lean_stream_required':True},
       'lean_stream_required':True,'lean_toolchain':binding,
       'lean_helper_sha256':driver.digest(driver.HERE/'lean_stream.py')}
    flag=driver.lean_override(m)[0]
    for phase in ['analysis','ipc','primitive','fullsync']:
        argv=driver.bazel_command(m,phase)
        assert argv.count(flag)==1 and '--nofetch' in argv and '--jobs=2' in argv
    source=Path(__file__).with_name('acquire.py').read_text()
    assert '*driver.lean_override(manifest)' in source  # same verifier supplies fetch override
    (Path(binding['path'])/'bin/lean').write_bytes(b'changed')
    for phase in ['analysis','ipc','primitive','fullsync']:
        with pytest.raises(ValueError):driver.bazel_command(m,phase)


def test_required_missing_or_changed_binding_denies_before_any_new_phase_process():
    m={'report':{'lean_stream_required':True},'lean_stream_required':True}
    with pytest.raises(ValueError):driver.lean_override(m)
    m['lean_stream_required']=False
    with pytest.raises(ValueError):driver.lean_override(m)


def test_extra_zero_frame_is_not_ignored_under_original_whole_input_pin(tmp_path):
    original=payload();extra=subprocess.check_output(['/usr/bin/zstd','-q','-c'],input=b'\0'*1024)
    with pytest.raises((ValueError,tarfile.TarError,OSError)):
        extract(tmp_path,original+extra,expected_size=len(original),expected_sha=hashlib.sha256(original).hexdigest())
    check_no_publication(tmp_path)


def test_real_pax_long_path_is_retained_and_manifest_fenced(tmp_path):
    name='test-root/lib/'+('long-name-'*18)+'.olean'
    data=payload([(name,b'all bytes',tarfile.REGTYPE)])
    binding=extract(tmp_path,data)
    assert (Path(binding['path'])/name.removeprefix('test-root/')).read_bytes()==b'all bytes'


def test_pax_body_bound_checked_before_allocation_or_member_read(tmp_path):
    h=tarfile.TarInfo('metadata');h.type=tarfile.XHDTYPE;h.size=1024**2+1
    data=subprocess.check_output(['/usr/bin/zstd','-q','-c'],input=h.tobuf(format=tarfile.GNU_FORMAT))
    with pytest.raises(ValueError,match='metadata_oversize'):extract(tmp_path,data)
    check_no_publication(tmp_path)


def test_helper_source_pin_denies_before_loading_any_candidate(tmp_path,monkeypatch):
    m={'report':{'lean_stream_required':True},'lean_stream_required':True,'lean_helper_sha256':'0'*64}
    def forbidden():raise AssertionError('helper must not load before source pin')
    monkeypatch.setattr(driver,'lean_helper',forbidden)
    with pytest.raises(ValueError,match='helper_source_changed'):driver.lean_override(m)


@pytest.mark.parametrize('names', [('Parent/a','parent/b'), ('é/a','e\u0301/b')])
def test_implicit_parent_aliases_deny_instead_of_merging(tmp_path, names):
    with pytest.raises(ValueError, match='duplicate'):
        extract(tmp_path, payload([('test-root/'+n,b'x',tarfile.REGTYPE) for n in names]))
    check_no_publication(tmp_path)
