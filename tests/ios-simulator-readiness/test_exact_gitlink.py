"""Disposable LOCAL init/fetch only; no clone/network/Apple/provider traffic."""
import hashlib
import resource
import subprocess

import pytest
from test_acquire import acquire

ROOT = 'https://github.com/TelegramMessenger/Telegram-iOS.git'
ORIGIN = 'https://github.com/fixture/public-child.git'


def git(repo, *args, check=True, file_limit=None):
    def limits():
        resource.setrlimit(resource.RLIMIT_FSIZE,(file_limit,file_limit))
    return subprocess.run(['git', *args],cwd=repo,env=acquire.clean_environment(),capture_output=True,text=True,
                          check=check,preexec_fn=limits if file_limit else None,timeout=20)


def commit(repo, message):
    git(repo,'add','.')
    git(repo,'-c','user.name=fixture','-c','user.email=fixture@example.invalid','commit','-qm',message)
    return git(repo,'rev-parse','HEAD').stdout.strip()


def history(tmp_path, *, large_head=False):
    src=tmp_path/'upstream-history';src.mkdir();git(src,'init','-q')
    (src/'old-history.bin').write_bytes(hashlib.shake_256(b'public-synthetic-history').digest(2*1024**2))
    ancestor=commit(src,'history')
    git(src,'tag','historical-tag')
    (src/'old-history.bin').unlink()
    (src/'required-model.bin').write_bytes(hashlib.shake_256(b'required-pinned-asset').digest(
        2*1024**2 if large_head else 8192))
    (src/'LICENSE').write_text('synthetic fixture license retained')
    (src/'BUILD').write_text('exports_files(["required-model.bin", "LICENSE"])\n')
    pin=commit(src,'pinned complete snapshot')
    (src/'later.bin').write_bytes(hashlib.shake_256(b'new-default-branch').digest(1024**2))
    latest=commit(src,'later default branch')
    git(src,'tag','latest-tag')
    return src,ancestor,pin,latest


def parent(tmp_path, pin, name='parent'):
    repo=tmp_path/name;repo.mkdir();git(repo,'init','-q')
    git(repo,'remote','add','origin',ROOT)
    (repo/'.gitmodules').write_text('[submodule "fixture"]\n path = nested/component\n url = '+ORIGIN+'\n')
    git(repo,'add','.gitmodules')
    git(repo,'update-index','--add','--cacheinfo','160000,'+pin+',nested/component')
    git(repo,'-c','user.name=fixture','-c','user.email=fixture@example.invalid','commit','-qm','parent pinned gitlink')
    rev=git(repo,'rev-parse','HEAD').stdout.strip()
    binding,=acquire.bound_submodules(repo,ROOT,rev)
    return repo,binding


def execute(repo, binding, upstream, *, limit=None):
    child,commands=acquire.exact_gitlink_plan(repo,binding)
    completed=[]
    for argv in commands:
        argv=list(argv)
        if 'fetch' in argv:
            # Test transport adapter substitutes ONLY a disposable local remote
            # for the planner's validated GitHub origin; runtime has no file route.
            assert argv[-2:] == ['origin',binding['revision']]
            argv[-2]=str(upstream)
        r=subprocess.run(argv,cwd=repo,env=acquire.clean_environment(),capture_output=True,text=True,
             timeout=20,check=False,preexec_fn=(lambda:resource.setrlimit(resource.RLIMIT_FSIZE,(limit,limit)))
             if limit and 'fetch' in argv else None)
        completed.append(r)
        if r.returncode:
            return child,commands,completed
    acquire.verify_exact_gitlink(child,binding)
    return child,commands,completed


def test_exact_old_pin_full_tree_without_history_default_head_tags_or_lazy_blobs(tmp_path):
    src,ancestor,pin,latest=history(tmp_path)
    repo,binding=parent(tmp_path,pin)
    child,commands,done=execute(repo,binding,src,limit=128*1024)
    assert all(r.returncode==0 for r in done)
    assert git(child,'rev-parse','HEAD').stdout.strip()==pin
    assert git(child,'rev-list','--count','HEAD').stdout.strip()=='1'
    assert git(child,'cat-file','-e',ancestor,check=False).returncode
    assert git(child,'cat-file','-e',latest,check=False).returncode
    assert git(child,'tag','--list').stdout==''
    assert git(child,'config','--get','extensions.partialClone',check=False).returncode
    expected=subprocess.check_output(['git','show',pin+':required-model.bin'],cwd=src)
    assert (child/'required-model.bin').read_bytes()==expected
    assert 'old-history.bin' not in git(child,'ls-files').stdout and not (child/'later.bin').exists()
    assert git(repo,'submodule','status').stdout[0]==' '
    assert git(repo,'status','--porcelain').stdout==''
    assert not any('--filter' in x or '--remote'==x or '--unshallow'==x for argv in commands for x in argv)
    assert sum('fetch' in argv for argv in commands)==1


def test_full_vs_shallow_pinned_tracked_snapshot_and_no_foreign_mutation(tmp_path):
    src,_,pin,_=history(tmp_path)
    exact,binding=parent(tmp_path,pin)
    child,_,done=execute(exact,binding,src)
    assert all(r.returncode==0 for r in done)
    full,_=parent(tmp_path,pin,'full-parent')
    target=full/'nested/component';target.mkdir(parents=True)
    git(target,'init','-q');git(target,'remote','add','origin',str(src));git(target,'fetch','origin')
    git(target,'checkout','--detach',pin)
    assert acquire.driver.tracked_snapshot(full)==acquire.driver.tracked_snapshot(exact)
    original=(child/'LICENSE').read_bytes()
    (child/'LICENSE').write_text('foreign mutation')
    with pytest.raises(subprocess.CalledProcessError):acquire.verify_exact_gitlink(child,binding)
    assert (child/'LICENSE').read_text()=='foreign mutation' and original!=b'foreign mutation'


def test_large_genuinely_required_blob_still_fails_limit_no_fallback_or_reuse(tmp_path):
    src,_,pin,_=history(tmp_path,large_head=True)
    repo,binding=parent(tmp_path,pin)
    child,commands,done=execute(repo,binding,src,limit=128*1024)
    assert done[-1].returncode!=0
    assert len(done)==4 and 'fetch' in commands[len(done)-1]
    with pytest.raises(ValueError,match='requires_reconciliation'):acquire.exact_gitlink_plan(repo,binding)
    assert child.exists()  # No automatic cleanup/refund/retry of uncertain partial state.


@pytest.mark.parametrize('bad', [{'revision':'HEAD'}, {'revision':'0'*40}, {'path':'../escape'},
    {'origin':'file:///owner/session'}, {'origin':'https://user:pass@github.com/x/y.git'},
    {'origin':'https://github.com.evil.invalid/x/y.git'}, {'extra':'unknown'}])
def test_unbound_input_denies_before_any_command_or_checkout(tmp_path,bad):
    binding={'path':'child','origin':ORIGIN,'revision':'1'*40};binding.update(bad)
    with pytest.raises(ValueError):acquire.exact_gitlink_plan(tmp_path,binding)
    assert list(tmp_path.iterdir())==[]


def test_symlink_or_existing_checkout_not_reset(tmp_path):
    binding={'path':'child','origin':ORIGIN,'revision':'1'*40}
    target=tmp_path/'foreign';target.mkdir();(target/'kept').write_text('untouched')
    (tmp_path/'child').symlink_to(target,target_is_directory=True)
    with pytest.raises(ValueError):acquire.exact_gitlink_plan(tmp_path,binding)
    assert (target/'kept').read_text()=='untouched'


def test_source_caps_and_diagnostics_unchanged():
    source=(acquire.Path(__file__).with_name('acquire.py')).read_text()
    assert 'file_limit=512 * 1024 ** 2, public_acquisition_diagnostics=True' in source
    assert 'remaining = 900 - (time.time() - began)' in source
    assert 'disk_limit=8 * GIB' in source and 'cache_limit=3 * GIB' in source
    assert '--depth=1' in source and "'--no-tags', '--no-recurse-submodules'" in source


def test_old_history_fetch_fails_same_fixture_cap_while_exact_pin_passes(tmp_path):
    src,_,pin,_=history(tmp_path)
    old=tmp_path/'old-unbounded-history';old.mkdir();git(old,'init','-q')
    git(old,'remote','add','origin',str(src))
    r=git(old,'-c','fetch.unpackLimit=0','fetch','origin',check=False,file_limit=128*1024)
    assert r.returncode!=0
    repo,binding=parent(tmp_path,pin)
    _,_,done=execute(repo,binding,src,limit=128*1024)
    assert all(r.returncode==0 for r in done)


def test_nested_relative_gitlink_audited_then_complete_snapshot(tmp_path):
    leafroot=tmp_path/'leaf-source';leafroot.mkdir()
    leaf,_,leafpin,_=history(leafroot)
    childsrc=tmp_path/'child-source';childsrc.mkdir();git(childsrc,'init','-q')
    (childsrc/'.gitmodules').write_text('[submodule "nested"]\n path = third/leaf\n url = ../public-leaf.git\n')
    git(childsrc,'add','.gitmodules')
    git(childsrc,'update-index','--add','--cacheinfo','160000,'+leafpin+',third/leaf')
    git(childsrc,'-c','user.name=fixture','-c','user.email=fixture@example.invalid','commit','-qm','nested pin')
    childpin=git(childsrc,'rev-parse','HEAD').stdout.strip()
    repo,binding=parent(tmp_path,childpin)
    child,_,done=execute(repo,binding,childsrc)
    assert all(r.returncode==0 for r in done)
    nested,=acquire.bound_submodules(child,ORIGIN,childpin)
    assert nested['origin']=='https://github.com/fixture/public-leaf.git'
    target,_,done=execute(child,nested,leaf)
    assert all(r.returncode==0 for r in done)
    assert (target/'required-model.bin').read_bytes()==subprocess.check_output(
        ['git','show',leafpin+':required-model.bin'],cwd=leaf)
    assert git(repo,'status','--porcelain').stdout==''
    assert all(line[0]==' ' for line in git(repo,'submodule','status','--recursive').stdout.splitlines())
    snapshot=acquire.driver.tracked_snapshot(repo)
    assert snapshot['nested/component']['tracked']['third/leaf']['gitlink']==leafpin
