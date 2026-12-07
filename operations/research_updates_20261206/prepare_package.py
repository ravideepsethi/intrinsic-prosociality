#!/usr/bin/env python3
"""Verify public source projections and restore an original package outside Git.

No model is executed and no existing destination is replaced. Original private
configuration is recovered only from a separately supplied, authenticated ZIP.
Expected runtime: 1–10 seconds for these small source archives.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[2]
MAN = ROOT / 'manifests/research_updates_20261206'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def safe_relative(name):
    p = PurePosixPath(name)
    require(bool(name) and not p.is_absolute() and '..' not in p.parts
            and '\\' not in name and ':' not in name and '\x00' not in name,
            'Unsafe relative path')
    return p


def public_form(data, spans):
    if not spans:
        return data
    text = data.decode('utf-8')
    chunks, last = [], 0
    for span in spans:
        start, end = span['start'], span['end']
        require(isinstance(start, int) and isinstance(end, int)
                and last <= start < end <= len(text), 'Invalid redaction offsets')
        chunks.extend([text[last:start], span['token']])
        last = end
    chunks.append(text[last:])
    return ''.join(chunks).encode('utf-8')


def validate_archive(archive, manifest, root=ROOT):
    require(digest(archive.read_bytes()) == manifest['archive_sha256'],
            'Original archive SHA-256 differs')
    entries = manifest['files'] + manifest['omitted']
    expected = {x['archive_member']: x for x in entries}
    require(len(expected) == len(entries), 'Duplicate manifest member')
    contents = {}
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            safe_relative(info.filename)
            require(not stat.S_ISLNK(info.external_attr >> 16), 'Archive symlink')
            if info.is_dir():
                continue
            require(info.filename not in contents and info.filename in expected,
                    'Duplicate or unregistered archive member')
            data = z.read(info)
            row = expected[info.filename]
            require(len(data) == row['original_bytes']
                    and digest(data) == row['original_sha256'], 'Original member differs')
            contents[info.filename] = data
    require(set(contents) == set(expected), 'Archive inventory differs')
    for row in manifest['files']:
        rel = safe_relative(row['path'])
        p = root.joinpath(*rel.parts)
        require(p.resolve().is_relative_to(root.resolve()) and not p.is_symlink(),
                'Public source escapes repository')
        data = p.read_bytes()
        require(len(data) == row['published_bytes']
                and digest(data) == row['published_sha256'], 'Public source differs')
        require(data == public_form(contents[row['archive_member']], row.get('redactions', [])),
                'Public source is not the recorded original projection')
    return contents


def restore(archive, manifest, output, root=ROOT):
    output = output.expanduser().absolute()
    require(not output.resolve().is_relative_to(root.resolve()),
            'Restore private configuration outside the public repository')
    require(not output.exists() and not output.is_symlink(), 'Output already exists')
    contents = validate_archive(archive, manifest, root)
    prefix = manifest['archive_root'].rstrip('/')
    output.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix='.prepare-lichess-', dir=output.parent))
    reserved = False
    try:
        for name, data in contents.items():
            require(name.startswith(prefix + '/'), 'Unexpected archive root')
            rel = safe_relative(name[len(prefix) + 1:])
            target = staging.joinpath(*rel.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            target.chmod(0o700 if target.suffix in {'.command', '.sh'} else 0o600)
        # mkdir is an exclusive reservation: concurrent creations fail safely.
        output.mkdir(mode=0o700)
        reserved = True
        for child in staging.iterdir():
            os.rename(child, output / child.name)
    except Exception:
        if reserved:
            shutil.rmtree(output)
        raise
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return {'status': 'ORIGINAL_PACKAGE_VERIFIED_AND_RESTORED',
            'files': len(contents), 'output': str(output), 'models_executed': 0}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--package', required=True)
    p.add_argument('--archive', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    index = json.loads((MAN / 'SOURCE_PACKAGE_INDEX.json').read_text())
    entry = next((x for x in index if x['package'] == args.package), None)
    require(entry is not None, 'Unknown package')
    manifest = json.loads((ROOT / entry['manifest']).read_text())
    print(json.dumps(restore(args.archive, manifest, args.output), indent=2))


if __name__ == '__main__':
    main()
