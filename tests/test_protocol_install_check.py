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
