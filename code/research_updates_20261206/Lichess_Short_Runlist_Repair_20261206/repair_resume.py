"""Continue the exact preceding run without rewriting its configuration.

Selection is read-only. The caller must authenticate current data and verify the
repair package before calling this module. Only unchanged B/E reports can use a
predecessor completion receipt; failed-family PRIVATE caches remain in place for
their own scientific checkpoint validators to examine.
"""
from pathlib import Path
import hashlib
import json

from common_run import ROOT, completed, read, sha


PREDECESSOR_PACKAGE_SHA = '6871256b274fb2b61c8fa59dca4f48e9a6c6856ab02bab3a20d9cdb86c174252'
RUN_RELATIVE = Path('derived/replication/short_runlist_v100_PRIVATE')
FAMILIES = frozenset(('iv', 'b', 'd', 'e', 'interval'))

# Read from the manifest above, independently checked against the recovered
# preceding package. Pin executable dependencies as well as the entry modules.
UNCHANGED_FILES = {
    'b': {
        'b_regions.py': 'a17620d8efd2b0c711b7e7ba2a3535848c76e3259edaf35fae2b45e06968be97',
        'requirements.txt': 'cbb32ee780cd5b087ec58be73cfdf192e2b23639cf14c61a5651f4b6d1b5ea26',
        'vendor/b_regions/baseline_clock_pooled.json': '79cb4d2569da49fa8351f7fe56d1a0e6e60fff0a4180de559641c4fb595b115e',
        'vendor/b_regions/r11/common.py': 'e58f3a76078e2d153ee9f8b160ab3956b306f16df9ef24b9d1a8eb6963e3faff',
        'vendor/b_regions/r11/design.py': '4175ef01dc8a93d68bf53900f7b4673631641f5c1350f35ec28261a6f3bfff24',
        'vendor/b_regions/r11/estimate.py': 'e7d41aed3865f557ea51f18e8a3f308b3004d1580dc2f886a3356f26dbd89cc5',
        'vendor/b_regions/r11/report.py': '7274137b6c6dba0a7156b8fbc12a8b3a28cf0fd7cb97cf4741a869c1a6c361c8',
    },
    'e': {
        'e_persistence.py': '23de6b26b49caa4c24a7e763ce15c6c00d37a187acf5042885453305b8cc42f4',
        'requirements.txt': 'cbb32ee780cd5b087ec58be73cfdf192e2b23639cf14c61a5651f4b6d1b5ea26',
    },
}


def identity_sha(identity):
    """Exactly the outer runner's canonical identity encoding."""
    return hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(',', ':'),
                                    allow_nan=False).encode()).hexdigest()


def _bound_config(run, expected_identity, expected_conf):
    """Malformed or changed predecessors are never silently trusted."""
    run = Path(run)
    config = run / 'config.json'
    try:
        if run.is_symlink() or config.is_symlink() or not config.is_file():
            return False
        value = read(config)
        return value == expected_identity and identity_sha(value) == expected_conf
    except (OSError, ValueError, TypeError):
        return False


def select_run(project, current_identity):
    """Return paths and identities; never create, move, delete, or rewrite files.

    The only predecessor candidate is recomputed from current authenticated
    inputs with the old package hash substituted. No folder glob or row-count
    match can authorize reuse. Keep config.json untouched when resumed, and
    write the repair identity only to the returned config_path.
    """
    current_conf = identity_sha(current_identity)
    # Deep copy also rejects unserializable input without mutating the caller.
    predecessor_identity = json.loads(json.dumps(current_identity, allow_nan=False))
    predecessor_identity['package_sha256'] = PREDECESSOR_PACKAGE_SHA
    predecessor_conf = identity_sha(predecessor_identity)
    root = Path(project).expanduser().resolve() / RUN_RELATIVE
    predecessor = root / predecessor_conf[:16]
    if _bound_config(predecessor, predecessor_identity, predecessor_conf):
        return dict(run=predecessor, current_conf=current_conf,
                    predecessor_conf=predecessor_conf, resumed_predecessor=True,
                    config_path=predecessor / 'repair-configs' / (current_conf + '.json'),
                    reason='EXACT_PREDECESSOR_INPUTS_AND_CONFIGURATION')

    run = root / current_conf[:16]
    config = run / 'config.json'
    if config.exists() or config.is_symlink():
        if not _bound_config(run, current_identity, current_conf):
            raise RuntimeError('Current repair directory has a different or invalid configuration: ' + str(run))
    elif run.is_symlink():
        raise RuntimeError('Current repair directory is symlinked: ' + str(run))
    return dict(run=run, current_conf=current_conf, predecessor_conf=None,
                resumed_predecessor=False, config_path=config,
                reason='NO_EXACT_PREDECESSOR_CONFIGURATION')


def unchanged_family(family, root=None):
    """True only for the pinned preceding B/E implementation and dependencies."""
    records = UNCHANGED_FILES.get(family)
    if not records:
        return False
    root = Path(ROOT if root is None else root)
    try:
        if root.is_symlink() or not root.is_dir():
            return False
        for relative, expected in records.items():
            path = root
            for part in Path(relative).parts:
                path = path / part
                if path.is_symlink():
                    return False
            if not path.is_file() or sha(path) != expected:
                return False
        return True
    except OSError:
        return False


def family_completion(selection, family, include_optional=False, root=None):
    """Return CURRENT, PREDECESSOR, or None; never upgrade an old receipt.

    Current repair receipts may cover any family. Predecessor receipts cover
    only byte-identical B/E code with unchanged reports and authenticated inputs.
    IV, D and interval outputs always need a current repair receipt, even while
    their original PRIVATE checkpoints are preserved in the selected directory.
    """
    if family not in FAMILIES:
        return None
    run = Path(selection['run'])
    out = run / 'families' / family
    if completed(out, selection['current_conf'], include_optional):
        return 'CURRENT'
    predecessor_conf = selection.get('predecessor_conf')
    if not selection.get('resumed_predecessor') or not predecessor_conf:
        return None
    try:
        config = read(run / 'config.json')
        if (run.is_symlink() or (run / 'config.json').is_symlink()
                or config.get('package_sha256') != PREDECESSOR_PACKAGE_SHA
                or identity_sha(config) != predecessor_conf):
            return None
    except (OSError, ValueError, TypeError, AttributeError):
        return None
    if unchanged_family(family, root) and completed(out, predecessor_conf, False):
        return 'PREDECESSOR'
    return None
