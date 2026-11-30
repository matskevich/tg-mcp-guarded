import json
import os
import subprocess
import sys
from pathlib import Path


def test_install_check_rejects_old_protocol_without_opening_a_session(tmp_path):
    package = tmp_path / 'telethon'
    (package / 'tl').mkdir(parents=True)
    (package / '__init__.py').write_text('__version__ = "1.40.0"\n')
    (package / 'tl/__init__.py').write_text('')
    (package / 'tl/alltlobjects.py').write_text('LAYER = 214\ntlobjects = {}\n')
    env = os.environ.copy()
    env['PYTHONPATH'] = str(tmp_path)
    script = Path(__file__).resolve().parents[1] / 'scripts/check_protocol_compatibility.py'
    result = subprocess.run([sys.executable, str(script)], env=env,
                            capture_output=True, text=True, check=False)
    assert result.returncode == 1
    observed = json.loads(result.stdout)
    assert observed['compatible'] is False
    assert observed['installed'] == '1.40.0'
    assert observed['session_opened'] is False


def test_stale_checkout_cannot_run_pip_before_protocol_floor_check(tmp_path):
    import shutil

    root = Path(__file__).resolve().parents[1]
    (tmp_path / 'scripts').mkdir()
    shutil.copy2(root / 'scripts/check_protocol_compatibility.py',
                 tmp_path / 'scripts/check_protocol_compatibility.py')
    shutil.copy2(root / 'Makefile', tmp_path / 'Makefile')
    (tmp_path / 'requirements.txt').write_text('telethon==1.40.0\n')
    bindir = tmp_path / 'bin'
    bindir.mkdir()
    python = bindir / 'python'
    marker = tmp_path / 'pip-ran'
    python.write_text(f'''#!{sys.executable}
import os, sys
from pathlib import Path
if sys.argv[1:3] == ['-m', 'pip']:
    Path({str(marker)!r}).write_text('unexpected dependency mutation')
    raise SystemExit(99)
os.execv(sys.executable, [sys.executable, *sys.argv[1:]])
''')
    python.chmod(0o755)
    env = os.environ.copy()
    env['PATH'] = str(bindir) + os.pathsep + env.get('PATH', '')
    result = subprocess.run(['make', 'install'], cwd=tmp_path, env=env,
                            capture_output=True, text=True, check=False)
    assert result.returncode != 0
    assert not marker.exists()
    assert '"compatible": false' in result.stdout
