"""Pinned public root and synthetic nested Git bindings; no clone/fetch/network."""
import subprocess

import pytest
from test_acquire import acquire

ROOT = 'https://github.com/TelegramMessenger/Telegram-iOS.git'
CHILD = 'https://github.com/TelegramMessenger/tgcalls.git'
LINK = '9437d612ae67620d25ae5cbd96c91ed0f831ed5a'
PATH = 'submodules/TgVoipWebrtc/tgcalls'


def resolve(url='../tgcalls.git', parent=ROOT, expected=ROOT, path=PATH, link=LINK):
    return acquire.resolve_submodule_url(parent, url, expected_origin=expected,
        parent_revision='4334a025cfdfcbf10ed5d98d5f07914797e7c19f', module_path=path,
        gitlink_revision=link)


def git(repo, *args):
    return acquire.driver.command(['git', *args], cwd=repo).strip()


def parent_repo(tmp_path, origin=ROOT, url='../tgcalls.git', module_path=PATH, blob=False):
    repo = tmp_path / 'parent'
    repo.mkdir()
    git(repo, 'init', '-q')
    (repo / '.gitmodules').write_text(
        f'[submodule "registered"]\n\tpath = {module_path}\n\turl = {url}\n')
    git(repo, 'add', '.gitmodules')
    if blob:
        item = repo / module_path
        item.parent.mkdir(parents=True, exist_ok=True)
        item.write_text('ordinary blob, not a gitlink')
        git(repo, 'add', module_path)
    else:
        git(repo, 'update-index', '--add', '--cacheinfo', '160000,' + LINK + ',' + module_path)
    git(repo, '-c', 'user.name=fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '-qm', 'fixture')
    git(repo, 'remote', 'add', 'origin', origin)
    return repo, git(repo, 'rev-parse', 'HEAD')


def test_exact_pinned_root_relative_tgcalls():
    assert resolve() == CHILD


def test_literal_https_pinned_repository_still_supported():
    assert resolve('https://github.com/public-owner/explicit-repository') == (
        'https://github.com/public-owner/explicit-repository.git')


def test_nested_relative_uses_actual_bound_parent_not_root():
    assert resolve('../webrtc.git', parent=CHILD, expected=CHILD, path='third_party/webrtc') == (
        'https://github.com/TelegramMessenger/webrtc.git')


def test_matches_real_git_relative_resolution_without_network(tmp_path):
    repo, rev = parent_repo(tmp_path)
    before = (repo / '.gitmodules').read_bytes()
    bindings = acquire.bound_submodules(repo, ROOT, rev)
    assert bindings == [{'path': PATH, 'origin': CHILD, 'revision': LINK}]
    # init resolves/registers metadata only; it does not fetch or clone a child.
    git(repo, 'submodule', 'init')
    assert git(repo, 'config', '--local', '--get', 'submodule.registered.url') == CHILD
    assert acquire.bound_submodules(repo, ROOT, rev) == bindings
    assert not (repo / PATH / '.git').exists()
    assert (repo / '.gitmodules').read_bytes() == before


def test_nested_real_git_binding(tmp_path):
    repo, rev = parent_repo(tmp_path, origin=CHILD, url='../webrtc.git', module_path='third_party/webrtc')
    binding, = acquire.bound_submodules(repo, CHILD, rev)
    git(repo, 'submodule', 'init')
    assert binding['origin'] == git(repo, 'config', '--local', '--get', 'submodule.registered.url')
    assert binding['origin'] == 'https://github.com/TelegramMessenger/webrtc.git'


@pytest.mark.parametrize('url', ['../../other-owner/repo.git', './child.git', '../repo.git/../other.git',
    '../bad%2frepo.git', '../repo.git?token=synthetic', '../repo.git#fragment',
    'git@github.com:owner/repo.git', 'ssh://git@github.com/owner/repo.git',
    'http://github.com/owner/repo.git', '//github.com/owner/repo.git',
    'https://synthetic:credential@github.com/owner/repo.git',
    'https://github.com.attacker.invalid/owner/repo.git', 'https://github.com/owner/repo.git?query',
    '../repo.git ', '../..'])
def test_unenrolled_or_escaping_transport_denied(url):
    with pytest.raises(ValueError):
        resolve(url)


@pytest.mark.parametrize('path', ['../outside', '/absolute', 'sub/../../outside', '.git/config',
                                 'sub/%2e%2e/outside', 'sub\\outside', ' leading'])
def test_module_path_escape_denied(path):
    with pytest.raises(ValueError, match='submodule_path_escape'):
        resolve(path=path)


@pytest.mark.parametrize('link', [None, True, '0' * 40, '1' * 39, 'not-a-revision'])
def test_gitlink_identity_required(link):
    with pytest.raises(ValueError, match='revision_binding_required'):
        resolve(link=link)


def test_unknown_parent_and_credentialed_parent_denied():
    with pytest.raises(ValueError, match='parent_origin_mismatch'):
        resolve(parent='https://github.com/unrelated/parent.git')
    with pytest.raises(ValueError):
        resolve(parent='https://synthetic:credential@github.com/TelegramMessenger/Telegram-iOS.git')


def test_parent_origin_revision_and_gitlink_fail_closed(tmp_path):
    repo, rev = parent_repo(tmp_path)
    with pytest.raises(ValueError, match='parent_origin_mismatch'):
        acquire.bound_submodules(repo, CHILD, rev)
    with pytest.raises(ValueError, match='parent_revision_mismatch'):
        acquire.bound_submodules(repo, ROOT, '1' * 40)
    git(repo, 'update-index', '--cacheinfo', '160000,' + '2' * 40 + ',' + PATH)
    before = git(repo, 'ls-files', '--stage')
    with pytest.raises(subprocess.CalledProcessError):
        acquire.bound_submodules(repo, ROOT, rev)
    assert git(repo, 'ls-files', '--stage') == before


def test_declared_path_must_be_actual_gitlink(tmp_path):
    repo, rev = parent_repo(tmp_path, blob=True)
    with pytest.raises(ValueError, match='gitlink_required'):
        acquire.bound_submodules(repo, ROOT, rev)


def test_foreign_gitmodules_bytes_not_overwritten(tmp_path):
    repo, rev = parent_repo(tmp_path)
    path = repo / '.gitmodules'
    path.write_text(path.read_text().replace('../tgcalls.git', 'https://unknown.invalid/repo.git'))
    before = path.read_bytes()
    with pytest.raises(subprocess.CalledProcessError):
        acquire.bound_submodules(repo, ROOT, rev)
    assert path.read_bytes() == before


def test_local_same_host_wrong_repository_override_denied(tmp_path):
    repo, rev = parent_repo(tmp_path)
    git(repo, 'config', 'submodule.registered.url', 'https://github.com/TelegramMessenger/wrong.git')
    with pytest.raises(ValueError, match='local_route_mismatch'):
        acquire.bound_submodules(repo, ROOT, rev)


def test_instead_of_wrong_repository_is_checked_without_contacting_remote(tmp_path):
    repo, rev = parent_repo(tmp_path)
    git(repo, 'config', 'url.https://github.com/TelegramMessenger/wrong.git.insteadOf', CHILD)
    with pytest.raises(ValueError, match='effective_route_mismatch'):
        acquire.bound_submodules(repo, ROOT, rev)


def test_filesystem_module_path_cannot_escape_parent(tmp_path):
    repo, rev = parent_repo(tmp_path)
    outside = tmp_path / 'outside'
    outside.mkdir()
    link = repo / PATH
    link.parent.mkdir(parents=True)
    link.symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match='path_escape_or_duplicate'):
        acquire.bound_submodules(repo, ROOT, rev)
