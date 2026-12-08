"""One scientific family per process prevents collisions among frozen modules."""
from pathlib import Path
import argparse, importlib, os, sys, time, traceback
from types import SimpleNamespace
for key in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','VECLIB_MAXIMUM_THREADS','NUMEXPR_NUM_THREADS','BLIS_NUM_THREADS'):
    os.environ[key] = '1'
sys.dont_write_bytecode = True
from common_run import ROOT, read, save, verify_tree

MODULES = {'iv': 'iv_short', 'b': 'b_regions', 'interval': 'interval_primary', 'd': 'd_patron', 'e': 'e_persistence'}

def main(request):
    verify_tree(ROOT)
    obj = read(request)
    args = SimpleNamespace(**obj['arguments'])
    for field in ('project', 'parent', 'primary_package', 'result_dir'):
        setattr(args, field, Path(getattr(args, field)))
    auth = read(obj['auth_path']); out = Path(obj['out'])
    (out / 'report').mkdir(parents=True, exist_ok=True)
    (out / 'PRIVATE').mkdir(parents=True, exist_ok=True)
    # Analytical families use cached files only. Environment installation is over.
    import socket
    def offline(*args, **kwargs):
        raise RuntimeError('Network access is disabled during analysis')
    socket.create_connection = offline
    socket.socket.connect = offline
    started = time.monotonic()
    try:
        module = importlib.import_module(MODULES[obj['family']])
        summary = module.run_family(args, auth, out)
        save(out / 'report/WORKER_RESULT.json', {'status': 'COMPLETE', 'family': obj['family'],
              'elapsed_seconds': time.monotonic() - started, 'summary': summary})
        return 0
    except Exception as exc:
        save(out / 'report/WORKER_RESULT.json', {'status': 'FAILED', 'family': obj['family'],
              'elapsed_seconds': time.monotonic() - started, 'error_type': type(exc).__name__, 'error': str(exc),
              'traceback': traceback.format_exc()})
        traceback.print_exc()
        return 1

if __name__ == '__main__':
    sys.exit(main(sys.argv[1]))
