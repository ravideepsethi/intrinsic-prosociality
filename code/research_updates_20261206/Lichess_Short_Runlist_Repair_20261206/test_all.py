#!/usr/bin/env python3
"""Run synthetic checks in isolated processes using the installed pinned Python."""
from pathlib import Path
import importlib.metadata, os, subprocess, sys, tempfile, time
from common_run import ROOT, primary_package, require

def main():
    require(sys.version_info[:2] == (3, 12), 'Tests require the pinned Python 3.12 environment')
    for line in (ROOT / 'requirements.txt').read_text().splitlines():
        if line.strip():
            name, version = line.split('==', 1)
            require(importlib.metadata.version(name) == version, 'Wrong test dependency: ' + name)
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix='lichess_runlist_tests_') as temp:
        env = dict(os.environ, LICHESS_PRIMARY_PACKAGE=str(primary_package(Path(temp))),
                   PYTHONDONTWRITEBYTECODE='1')
        for name in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','VECLIB_MAXIMUM_THREADS','NUMEXPR_NUM_THREADS','BLIS_NUM_THREADS'):
            env[name] = '1'
        for name in ('test_iv_short', 'test_position_pipeline', 'test_b_regions', 'test_interval_primary', 'test_interval_pipeline', 'test_d_patron', 'test_e_persistence', 'test_repair_resume', 'test_launcher'):
            print('\nTesting ' + name, flush=True)
            subprocess.run([sys.executable, '-B', '-m', 'unittest', '-v', name], cwd=ROOT, env=env, check=True)
    print('All synthetic checks passed in %.1f seconds. No private analyses were run.' % (time.monotonic()-started))
    return 0

if __name__ == '__main__':
    sys.exit(main())
