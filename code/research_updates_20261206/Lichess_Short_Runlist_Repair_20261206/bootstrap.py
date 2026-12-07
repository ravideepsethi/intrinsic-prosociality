#!/usr/bin/env python3
"""Provision Python 3.12 when necessary, then run the verified package."""
from pathlib import Path
import importlib.util, json, os, shutil, subprocess, sys, tempfile
from common_run import ROOT, require, verify_tree

def probe(p, expected=None):
    code = 'import sys; assert sys.version_info[:2]==(3,12)'
    args = [str(p), '-c', code]
    if expected is not None:
        args[2] += '; import json,importlib.metadata as m; assert all(m.version(k)==v for k,v in json.loads(sys.argv[1]).items())'
        args.append(json.dumps(expected))
    try:
        return subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False

def find_conda():
    home = Path.home()
    candidates = [os.environ.get('CONDA_EXE'), shutil.which('conda'),
                  str(Path(sys.prefix) / 'bin/conda'),
                  *[str(home / name / 'bin/conda') for name in ('miniforge3','miniconda3','anaconda3')],
                  '/opt/anaconda3/bin/conda', '/opt/miniconda3/bin/conda', '/opt/homebrew/bin/conda']
    for p in dict.fromkeys(v for v in candidates if v):
        try:
            if subprocess.run([p, '--version'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30).returncode == 0:
                return p
        except (OSError, subprocess.TimeoutExpired):
            pass
    raise RuntimeError('Python 3.12 and Conda were not found. Run this launcher from your existing (base) Terminal.')

def environment(desktop):
    expected = dict(line.split('==', 1) for line in (ROOT / 'requirements.txt').read_text().splitlines() if line.strip())
    dedicated = [desktop / 'Lichess_Primary_Python312_env',
                 *sorted(desktop.glob('Lichess_Primary_Python312_env_recovery_*')),
                 desktop / 'Lichess_Primary_Environment']
    candidates = [p / 'bin/python' for p in dedicated] + [desktop / 'Patron_Resolution_env/bin/python', Path(sys.executable)]
    candidates += [Path(p) for p in (shutil.which('python3.12'), '/opt/homebrew/bin/python3.12', '/usr/local/bin/python3.12') if p]
    for p in dict.fromkeys(candidates):
        if probe(p, expected):
            print('Using verified environment: ' + str(p), flush=True)
            return p
    target = next((p for p in dedicated if not p.is_symlink() and probe(p / 'bin/python')), None)
    if target is None:
        target = desktop / 'Lichess_Primary_Python312_env'
        if target.exists() or target.is_symlink():
            target = Path(tempfile.mkdtemp(prefix='Lichess_Primary_Python312_env_recovery_', dir=desktop))
        base = next((p for p in candidates if probe(p)), None)
        if base:
            subprocess.run([str(base), '-m', 'venv', str(target)], check=True)
        else:
            conda = find_conda()
            print('Installing separate Python 3.12 environment; estimated setup 5-15 minutes.', flush=True)
            subprocess.run([conda, 'create', '--yes', '--prefix', str(target), '--override-channels',
                            '--channel', 'conda-forge', '--no-default-packages', 'python=3.12', 'pip'], check=True)
    python = target / 'bin/python'
    require(probe(python), 'The new interpreter is not Python 3.12')
    subprocess.run([str(python), '-m', 'pip', 'install', '--disable-pip-version-check', '-r', str(ROOT / 'requirements.txt')], check=True)
    require(probe(python, expected), 'Pinned package validation failed; analysis was not started')
    return python

def main():
    verify_tree(ROOT)
    desktop = Path.home() / 'Desktop/Lichess_Desktop'; desktop.mkdir(parents=True, exist_ok=True)
    python = environment(desktop)
    return subprocess.call([str(python), str(ROOT / 'run.py'), *sys.argv[1:]], cwd=ROOT)

if __name__ == '__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception as exc:
        print('STOPPED: ' + str(exc), file=sys.stderr)
        sys.exit(1)
