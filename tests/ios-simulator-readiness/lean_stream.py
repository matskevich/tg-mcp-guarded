"""Pinned Lean full-stream/full-tree quarantine. No compiler runs before verification.

CLI is only for the separately authorized disposable public acquisition phase.
Every regular materialized file retains the existing kernel512MiB guard; an
explicit exact incoming-byte limit is independent of that physical constraint.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import stat
import subprocess
import tarfile
import threading
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

SIZE = 562038070
SHA = '65f22a4f047738ec742667b3247e836a86ebf06eabc12655c3dee00637e37866'
ROOT = 'lean-4.34.1-darwin_aarch64'
URL = 'https://github.com/leanprover/lean4/releases/download/v4.34.1/' + ROOT + '.tar.zst'
BUILD_SHA = '1f5c4768598b934dcee863031a17244583d07022442fc46c5d2f54fc74536e5f'
LIMIT = 512 * 1024 ** 2
OVERRIDE = '+http_archive+lean_toolchain'
CERT = '.verified-lean.json'
CHUNK = 65536


def digest(path):
    sha = hashlib.sha256()
    with Path(path).open('rb') as stream:
        while data := stream.read(CHUNK): sha.update(data)
    return sha.hexdigest()


def tree(root):
    result = {}
    for path in sorted(Path(root).rglob('*')):
        rel = path.relative_to(root).as_posix()
        if rel == CERT: continue
        st = path.lstat()
        if path.is_symlink() or not (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode)):
            raise ValueError('lean_tree_type_changed')
        result[rel] = {'kind': 'dir' if path.is_dir() else 'file', 'mode': stat.S_IMODE(st.st_mode)}
        if path.is_file(): result[rel].update(bytes=st.st_size, sha256=digest(path))
    return result


def safe_name(name, root_name):
    parts = name.rstrip('/').split('/')
    if (not parts or parts[0] != root_name or any(p in ('', '.', '..') for p in parts)
            or any(c in name for c in ('\\', '\0', ':')) or name.startswith('/')):
        raise ValueError('lean_archive_path_rejected')
    return '/'.join(parts[1:])


def extract_verified(stream, destination, build, *, expected_size=SIZE, expected_sha=SHA,
                     root_name=ROOT, member_limit=LIMIT, total_limit=8 * 1024 ** 3,
                     deadline=None, reserve=2 * 1024 ** 3, decoder=None):
    """Scaled pins/limits are injectable ONLY for isolated synthetic fixtures."""
    destination, build = Path(destination), Path(build)
    pending = destination.with_name(destination.name + '.pending')
    if destination.exists() or pending.exists() or destination.is_symlink() or pending.is_symlink():
        raise ValueError('lean_existing_state_requires_reconciliation')
    if not decoder: decoder = shutil.which('zstd')
    if not decoder: raise ValueError('installed_zstd_unavailable_no_install')
    pending.mkdir()
    state = {'bytes': 0, 'hash': hashlib.sha256(), 'error': None}
    stop = threading.Event()
    stderr_path = pending.with_name(pending.name + '.decoder.stderr')
    stderr = stderr_path.open('xb')
    try:
        proc = subprocess.Popen([decoder, '-q', '-dc'], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=stderr, env={k: os.environ[k] for k in ('HOME','PATH','LANG','TMPDIR')
                                                   if k in os.environ})
    except OSError:
        stderr.close()
        raise  # Retain unpublished quarantine; no effect is inferred from absence.

    def check():
        if deadline is not None and time.time() >= deadline: raise ValueError('lean_acquisition_deadline')
        fs = os.statvfs(pending)
        if fs.f_bavail * fs.f_frsize < reserve: raise ValueError('lean_disk_reserve_reached')

    def pump():
        try:
            while not stop.is_set():
                check()
                data = stream.read(CHUNK)
                if not data: break
                state['bytes'] += len(data)
                if state['bytes'] > expected_size: raise ValueError('lean_incoming_byte_bound')
                state['hash'].update(data)
                proc.stdin.write(data)
            proc.stdin.close()
        except Exception as error:  # noqa: BLE001 - record only a typed local failure
            state['error'] = error
            try: proc.stdin.close()
            except OSError: pass
    producer = threading.Thread(target=pump, name='lean-owned-stream-pipe', daemon=True)
    producer.start()
    entries, seen, path_spellings, expanded = [], set(), {}, 0
    end_markers = []

    class Header(tarfile.TarInfo):
        @classmethod
        def fromtarfile(cls, archive):
            return cls._fromtarfile(archive)

        @classmethod
        def _fromtarfile(cls, archive, **kwargs):
            # Route both pre/post security-backport tarfile implementations
            # through our header bound before any PAX body is allocated.
            buf = archive.fileobj.read(512)
            value = cls.frombuf(buf, archive.encoding, archive.errors)
            value.offset = archive.fileobj.tell() - 512
            return value._proc_member(archive)

        @classmethod
        def frombuf(cls, buf, encoding, errors):
            if len(buf) == 512 and not any(buf): end_markers.append(True)
            value = super().frombuf(buf, encoding, errors)
            # Bound metadata BEFORE tarfile can allocate a PAX/long-name body.
            if value.type in (tarfile.XHDTYPE, tarfile.XGLTYPE, tarfile.GNUTYPE_LONGNAME,
                              tarfile.GNUTYPE_LONGLINK) and value.size > 1024 * 1024:
                raise ValueError('lean_archive_metadata_oversize')
            if value.type == tarfile.GNUTYPE_SPARSE: raise ValueError('lean_sparse_rejected')
            return value

        def _proc_gnusparse_00(self, *args): raise ValueError('lean_sparse_rejected')
        def _proc_gnusparse_01(self, *args): raise ValueError('lean_sparse_rejected')
        def _proc_gnusparse_10(self, *args): raise ValueError('lean_sparse_rejected')

    try:
        with tarfile.open(fileobj=proc.stdout, mode='r|', bufsize=512, tarinfo=Header) as archive:
            for member in archive:
                check()
                rel = safe_name(member.name, root_name)
                key = unicodedata.normalize('NFD', rel).casefold()
                if key in seen: raise ValueError('lean_duplicate_archive_path')
                seen.add(key)
                # APFS may be case/Unicode-insensitive. Fence implicit parent
                # directories too, so different spellings cannot silently merge.
                parts = rel.split('/') if rel else []
                for depth in range(1, len(parts) + 1):
                    prefix = '/'.join(parts[:depth])
                    normalized = unicodedata.normalize('NFD', prefix).casefold()
                    if normalized in path_spellings and path_spellings[normalized] != prefix:
                        raise ValueError('lean_duplicate_archive_path')
                    path_spellings[normalized] = prefix
                if (not (member.isdir() or member.isfile()) or member.sparse is not None
                        or any(k.startswith('GNU.sparse') for k in member.pax_headers)
                        or member.mode & 0o7000 or (member.isdir() and member.size != 0)):
                    raise ValueError('lean_archive_type_rejected')
                if member.size < 0 or member.size > member_limit: raise ValueError('lean_member_oversize')
                expanded += member.size
                if expanded > total_limit: raise ValueError('lean_aggregate_extraction_bound')
                target = pending / rel
                if rel in (CERT, 'BUILD', 'BUILD.bazel', 'WORKSPACE', 'WORKSPACE.bazel'):
                    raise ValueError('lean_repository_metadata_conflict')
                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                elif not rel:
                    raise ValueError('lean_archive_root_not_directory')
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.extractfile(member) as source, target.open('xb') as output:
                        count = 0
                        while data := source.read(CHUNK):
                            check(); count += len(data)
                            if count > member_limit: raise ValueError('lean_member_oversize')
                            output.write(data)
                        if count != member.size: raise ValueError('lean_truncated_member')
                        output.flush(); os.fsync(output.fileno())
                if rel and not member.isdir():
                    os.chmod(target, member.mode & 0o777)
                entries.append({'path': rel, 'type': 'dir' if member.isdir() else 'file',
                                'bytes': member.size, 'mode': member.mode & 0o777})
        # tarfile(bufsize512) has consumed only the first end marker. Drain all
        # decoder output: concatenated nonzero content is never silently ignored.
        trailing = 0
        while data := proc.stdout.read(CHUNK):
            check(); trailing += len(data)
            if any(data) or trailing > 1024 * 1024: raise ValueError('lean_trailing_decoded_content')
        if not end_markers or trailing < 512: raise ValueError('lean_tar_end_markers_missing')
        producer.join(timeout=35)
        if producer.is_alive(): raise ValueError('lean_producer_not_finished')
        if state['error'] is not None: raise ValueError('lean_stream_producer_failed') from state['error']
        if proc.wait(timeout=5) != 0: raise ValueError('lean_decoder_failed')
        if state['bytes'] != expected_size: raise ValueError('lean_incoming_size_mismatch')
        if state['hash'].hexdigest() != expected_sha: raise ValueError('lean_archive_hash_mismatch')
        if not (pending / 'bin/lean').is_file(): raise ValueError('lean_binary_missing')
        # Only after complete input/hash/decoder success may repository metadata
        # and a certificate be installed. None of the extracted code was run.
        for entry in sorted(entries, key=lambda e: e['path'].count('/'), reverse=True):
            if entry['path'] and entry['type'] == 'dir':
                os.chmod(pending / entry['path'], entry['mode'])
        shutil.copyfile(build, pending / 'BUILD.bazel')
        (pending / 'WORKSPACE.bazel').write_text('')
        for metadata in ('BUILD.bazel', 'WORKSPACE.bazel'):
            with (pending / metadata).open('rb') as written:
                os.fsync(written.fileno())
        root_mode = next((e['mode'] for e in entries if e['path'] == ''), 0o755)
        if root_mode & 0o500 != 0o500: raise ValueError('lean_root_unreadable')
        record = {'version': 1, 'root_mode': root_mode, 'archive_bytes': expected_size, 'archive_sha256': expected_sha,
                  'root_name': root_name, 'build_sha256': digest(build), 'archive_entries': entries,
                  'expanded_bytes': expanded, 'tree': tree(pending), 'decoder_exit': 0,
                  'full_EOF_hash_decoder_verified': True}
        with (pending / CERT).open('x') as output:
            json.dump(record, output, sort_keys=True); output.write('\n'); output.flush(); os.fsync(output.fileno())
        for directory in [p for p in pending.rglob('*') if p.is_dir()] + [pending]:
            fd = os.open(directory, os.O_DIRECTORY); os.fsync(fd); os.close(fd)
        os.chmod(pending, root_mode)
        check()
        if destination.exists(): raise ValueError('lean_publication_target_changed')
        os.rename(pending, destination)
        fd = os.open(destination.parent, os.O_DIRECTORY); os.fsync(fd); os.close(fd)
        return {'path': str(destination.resolve()), 'certificate_sha256': digest(destination / CERT)}
    finally:
        stop.set()
        if proc.poll() is None: proc.kill()  # only this owned decoder, never a service
        proc.wait(timeout=5)
        producer.join(timeout=35)
        proc.stdout.close()
        stderr.close()
        if producer.is_alive(): raise ValueError('lean_owned_producer_still_running')


def verify_binding(binding, *, expected_size=SIZE, expected_sha=SHA, build_sha=BUILD_SHA, expected_root=ROOT):
    if type(binding) is not dict or set(binding) != {'path', 'certificate_sha256'}:
        raise ValueError('lean_binding_required')
    if type(binding['path']) is not str or type(binding['certificate_sha256']) is not str:
        raise ValueError('lean_binding_type_invalid')
    root = Path(binding['path'])
    if not root.is_absolute() or root.resolve() != root or root.is_symlink() or not root.is_dir(): raise ValueError('lean_bound_tree_missing')
    cert = root / CERT
    if cert.is_symlink() or digest(cert) != binding['certificate_sha256']:
        raise ValueError('lean_certificate_changed')
    record = json.loads(cert.read_text())
    if (type(record['version']) is not int or record['version'] != 1
            or type(record['archive_bytes']) is not int or record['archive_bytes'] != expected_size
            or record['root_name'] != expected_root
            or stat.S_IMODE(root.stat().st_mode) != record['root_mode']
            or record['archive_sha256'] != expected_sha or record['build_sha256'] != build_sha
            or record['full_EOF_hash_decoder_verified'] is not True
            or type(record['decoder_exit']) is not int or record['decoder_exit'] != 0
            or record['tree'] != tree(root) or digest(root / 'BUILD.bazel') != build_sha):
        raise ValueError('lean_bound_tree_changed')
    return ['--override_repository=' + OVERRIDE + '=' + str(root.resolve())]


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True); parser.add_argument('--workspace', required=True)
    parser.add_argument('--scoped-root', required=True); parser.add_argument('--deadline', type=float, required=True)
    args = parser.parse_args()
    build = Path(args.source) / 'build-system/lean/lean_toolchain.BUILD'
    if digest(build) != BUILD_SHA: raise ValueError('lean_pinned_BUILD_drift')
    used = int(subprocess.check_output(['/usr/bin/du', '-sk', args.scoped_root], text=True).split()[0]) * 1024
    remaining = 8 * 1024 ** 3 - used
    if remaining <= 0: raise ValueError('lean_scoped_disk_unavailable')
    class Redirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            check_url(newurl)
            return super().redirect_request(req, fp, code, msg, headers, newurl)
    def check_url(url):
        p = urllib.parse.urlsplit(url)
        if (p.scheme != 'https' or p.hostname not in {'github.com', 'release-assets.githubusercontent.com',
                'objects.githubusercontent.com'} or p.username or p.password or p.port not in (443,None)):
            raise ValueError('lean_public_origin_rejected')
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), Redirect())
    with opener.open(URL, timeout=30) as stream:
        binding = extract_verified(stream, Path(args.workspace) / 'verified-lean', build,
                                   total_limit=remaining, deadline=args.deadline)
    verify_binding(binding)
    (Path(args.workspace) / 'lean-binding.json').write_text(json.dumps(binding, sort_keys=True)+'\n')
    print(json.dumps({'lean_archive': SHA, 'bytes': SIZE, 'verified': True, 'not_readiness': True}))


if __name__ == '__main__': cli()
