#!/usr/bin/env python3
"""Use a matching existing interpreter or an isolated pinned environment."""
from pathlib import Path
import os,sys,shutil,subprocess,json
ROOT=Path(__file__).resolve().parent
EXPECTED={line.split('==')[0]:line.split('==')[1] for line in (ROOT/'requirements.txt').read_text().splitlines() if line.strip()}
def matches(p):
    code='import sys,json,importlib.metadata as m; e=json.loads(sys.argv[1]); assert sys.version_info[:2]==(3,12); assert all(m.version(k)==v for k,v in e.items())'
    try:return subprocess.run([str(p),'-c',code,json.dumps(EXPECTED)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=30).returncode==0
    except (OSError,subprocess.TimeoutExpired):return False
def main():
    desktop=Path.home()/'Desktop/Lichess_Desktop'
    env=desktop/'Lichess_Primary_Environment'
    candidates=[env/'bin/python',Path(sys.executable)]
    for name in ('python3.12','python3'):
        found=shutil.which(name)
        if found:candidates.append(Path(found))
    candidates += [Path('/opt/homebrew/bin/python3.12'),Path('/usr/local/bin/python3.12')]
    candidates += sorted(desktop.glob('*/bin/python'))
    candidates += sorted(desktop.glob('*/*/bin/python'))
    for root in ('miniforge3','miniconda3','anaconda3'):
        candidates += [Path.home()/root/'bin/python',*sorted((Path.home()/root/'envs').glob('*/bin/python'))]
    if os.environ.get('CONDA_PREFIX'):candidates.append(Path(os.environ['CONDA_PREFIX'])/'bin/python')
    for py in dict.fromkeys(candidates):
        if matches(py):
            print('Using validated Python environment: '+str(py),flush=True)
            return subprocess.call([str(py),str(ROOT/'run.py'),*sys.argv[1:]],cwd=ROOT)
    base=None
    for py in dict.fromkeys(candidates):
        try:
            if subprocess.run([str(py),'-c','import sys; assert sys.version_info[:2]==(3,12)'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=20).returncode==0:
                base=py;break
        except (OSError,subprocess.TimeoutExpired):pass
    if base is None:
        raise RuntimeError('Python 3.12 was not found. Activate the Python 3.12 environment that ran the November checklist, then run bash RUN.command again.')
    if not (env/'bin/python').exists():
        desktop.mkdir(parents=True,exist_ok=True)
        subprocess.run([str(base),'-m','venv',str(env)],check=True)
    py=env/'bin/python'
    print('Preparing a separate environment in Lichess_Desktop; your base environment is unchanged.',flush=True)
    subprocess.run([str(py),'-m','pip','install','-r',str(ROOT/'requirements.txt')],check=True)
    if not matches(py):raise RuntimeError('Pinned environment validation failed; no analysis was started.')
    return subprocess.call([str(py),str(ROOT/'run.py'),*sys.argv[1:]],cwd=ROOT)
if __name__=='__main__':sys.exit(main())
