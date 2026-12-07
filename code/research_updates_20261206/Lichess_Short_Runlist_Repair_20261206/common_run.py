"""Small, standard-library-only installation and checkpoint utilities."""
from pathlib import Path, PurePosixPath
import hashlib, json, os, stat, tempfile, zipfile

ROOT = Path(__file__).resolve().parent
PRIMARY_NAME = 'Lichess_Primary_Companions_20261205'
PRIMARY_ZIP_SHA = '66565cb473a17c38a7cc92ed6f3be33588d5ed15400db9d4feab7cc6224be752'
PRIMARY_MANIFEST_SHA = 'a9952bf0e9043d1262d17793499df99c115b286fb229cc88f5106dff07eca232'

def require(ok, message):
    if not ok:
        raise RuntimeError(message)

def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()

def read(path):
    return json.loads(Path(path).read_text())

def save(path, value):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.writing')
    temp.write_text(json.dumps(value, indent=2, allow_nan=False, default=str) + '\n')
    os.replace(temp, path)

def verify_tree(root, manifest_hash=None):
    root = Path(root)
    require(root.is_dir() and not root.is_symlink(), 'Missing or symlinked package: ' + str(root))
    manifest = root / 'CHECKSUMS.sha256'
    require(not manifest.is_symlink(), 'Symlinked package manifest')
    if manifest_hash:
        require(sha(manifest) == manifest_hash, 'Package manifest differs: ' + str(root))
    names = set()
    for line in manifest.read_text().splitlines():
        digest, name = line.split('  ', 1)
        rel = PurePosixPath(name)
        require(not rel.is_absolute() and '..' not in rel.parts and '\\' not in name and name not in names,
                'Invalid or duplicated manifest entry')
        names.add(name); path = root
        for part in rel.parts:
            path = path / part
            require(not path.is_symlink(), 'Symlinked payload: ' + name)
        require(path.is_file() and sha(path) == digest, 'Package file differs: ' + name)
    require(bool(names), 'Empty package manifest')

def primary_package(desktop):
    """Reuse the exact prior package; restore it without modifying an old copy."""
    desktop = Path(desktop); desktop.mkdir(parents=True, exist_ok=True)
    canonical = desktop / PRIMARY_NAME
    for p in [canonical, *sorted(desktop.glob(PRIMARY_NAME + '_RECOVERED_*'))]:
        try:
            verify_tree(p, PRIMARY_MANIFEST_SHA)
            return p
        except (RuntimeError, OSError, ValueError):
            pass
    archive = ROOT / 'original_primary.zip'
    require(sha(archive) == PRIMARY_ZIP_SHA, 'Bundled primary archive changed')
    with zipfile.ZipFile(archive) as z:
        entries = []
        seen = set()
        for item in z.infolist():
            p = PurePosixPath(item.filename)
            require(not p.is_absolute() and '..' not in p.parts and '\\' not in item.filename
                    and p.parts[0] == PRIMARY_NAME and not stat.S_ISLNK(item.external_attr >> 16),
                    'Invalid primary archive entry')
            if len(p.parts) == 1:
                continue
            rel = Path(*p.parts[1:])
            require(str(rel) not in seen, 'Duplicate primary archive entry')
            seen.add(str(rel)); entries.append((item, rel))
        try:
            canonical.mkdir(exist_ok=False); installed = canonical
        except FileExistsError:
            installed = Path(tempfile.mkdtemp(prefix=PRIMARY_NAME + '_RECOVERED_', dir=desktop))
        for item, rel in entries:
            target = installed / rel
            if item.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open('xb') as f:
                    f.write(z.read(item))
    verify_tree(installed, PRIMARY_MANIFEST_SHA)
    return installed

def completed(out, identity, include_optional):
    """Only a matching successful receipt and unchanged report files are reused."""
    out = Path(out)
    try:
        receipt = read(out / 'COMPLETE.json')
        if receipt.get('identity') != identity or receipt.get('status') != 'COMPLETE':
            return False
        if include_optional and not receipt.get('include_optional'):
            return False
        actual = {p.relative_to(out / 'report').as_posix() for p in (out / 'report').rglob('*') if p.is_file()}
        expected = {item['name'] for item in receipt['reports']}
        if actual != expected or len(expected) != len(receipt['reports']):
            return False
        for item in receipt['reports']:
            p = out / 'report' / item['name']
            require(p.resolve().is_relative_to((out / 'report').resolve()), 'Invalid report path')
            require(not any(x.is_symlink() for x in [p, *p.parents] if x != out.parent), 'Symlinked report path')
            if not p.is_file() or sha(p) != item['sha256']:
                return False
        return bool(receipt['reports'])
    except (OSError, ValueError, KeyError, RuntimeError):
        return False

def seal(out, identity, include_optional):
    out = Path(out)
    reports = [{'name': p.relative_to(out / 'report').as_posix(), 'sha256': sha(p)}
               for p in sorted((out / 'report').rglob('*')) if p.is_file()]
    require(bool(reports), 'Family produced no reports')
    save(out / 'COMPLETE.json', {'status': 'COMPLETE', 'identity': identity,
                               'include_optional': include_optional, 'reports': reports})
