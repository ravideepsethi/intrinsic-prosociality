#!/usr/bin/env python3
"""Offline public-release integrity and aggregate checks. Expected time: 5–30 s."""
import ast
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import time

from scientific_verification import verify_report

ROOT = Path(__file__).resolve().parents[2]
TAG = 'research_updates_20261206'
MAN = ROOT / 'manifests' / TAG
CATEGORIES = ('code', 'docs', 'manifests', 'operations', 'results')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def path_in_repo(name):
    rel = PurePosixPath(name)
    require(name and not rel.is_absolute() and '..' not in rel.parts
            and '\\' not in name and ':' not in name, 'Unsafe manifest path')
    p = ROOT.joinpath(*rel.parts)
    require(not p.is_symlink() and p.resolve().is_relative_to(ROOT), 'Escaped or symlinked path')
    return p


def verify():
    started = time.perf_counter()
    expected = {}
    for line in (MAN / 'PUBLIC_SHA256SUMS.txt').read_text().splitlines():
        digest, name = line.split('  ', 1)
        require(re.fullmatch('[0-9a-f]{64}', digest) is not None, 'Invalid digest')
        require(name not in expected, 'Duplicate inventory path')
        p = path_in_repo(name)
        require(p.is_file() and sha(p) == digest, 'Hash mismatch: ' + name)
        expected[name] = digest
    actual = {'README.md', '.gitattributes'}
    for category in CATEGORIES:
        for p in (ROOT / category / TAG).rglob('*'):
            if p.is_file() and '__pycache__' not in p.parts and p.name != 'PUBLIC_SHA256SUMS.txt':
                actual.add(p.relative_to(ROOT).as_posix())
    require(set(expected) == actual, 'Publication file inventory differs')
    packages = json.loads((MAN / 'SOURCE_PACKAGE_INDEX.json').read_text())
    source_files = set()
    for package in packages:
        manifest = json.loads(path_in_repo(package['manifest']).read_text())
        require(manifest['archive_sha256'] == package['archive_sha256'], 'Source archive binding differs')
        for entry in manifest['files']:
            p = path_in_repo(entry['path'])
            require(sha(p) == entry['published_sha256'] and p.stat().st_size == entry['published_bytes'],
                    'Source publication binding differs')
            require(entry['path'] not in source_files, 'Duplicate public source')
            source_files.add(entry['path'])
    require(source_files == {x for x in actual if x.startswith('code/')}, 'Unregistered source file')
    results = json.loads((MAN / 'RESULT_FILES.json').read_text())
    result_files = set()
    for entry in results['files']:
        p = path_in_repo(entry['public_path'])
        require(sha(p) == entry['public_sha256'] and p.stat().st_size == entry['public_bytes'],
                'Result publication binding differs')
        require(entry['public_path'] not in result_files, 'Duplicate public result')
        result_files.add(entry['public_path'])
    require(result_files == {x for x in actual if x.startswith('results/')}, 'Unregistered result file')
    python_count = shell_count = 0
    for name in sorted(actual):
        p = path_in_repo(name)
        original = name.removesuffix('.in')
        require(p.suffix.lower() not in {'.zip', '.pgn', '.parquet', '.arrow', '.feather', '.db', '.sqlite'},
                'Unexpected archive or row-data file')
        text = p.read_text(encoding='utf-8')
        if original.endswith(('.py', '.py.txt')):
            ast.parse(text, filename=name)
            python_count += 1
        elif original.endswith(('.sh', '.command')):
            subprocess.run(['bash', '-n', str(p)], check=True, capture_output=True)
            shell_count += 1
        # Only actual local roots, not explanatory field names or schema IDs.
        # These original synthetic tests/documentation use generic drive names.
        privacy_text = re.sub(r'/Vol' r'umes/(?:fixture|other|OTHER)/', '__SYNTHETIC_ROOT__/', text)
        require(not re.search(r'/(?:Users|Volumes|workspace/scratch)/', privacy_text),
                'Machine-specific root in public text: ' + name)
        require(not re.search(r'(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})', text),
                'Credential-like value in public text: ' + name)
    scientific = verify_report(ROOT / 'results' / TAG / 'report')
    return {'status': 'PUBLIC_RELEASE_VERIFIED', 'public_files': len(actual),
            'source_packages': len(packages), 'source_files': len(source_files),
            'result_files': len(result_files), 'python_syntax_checks': python_count,
            'shell_syntax_checks': shell_count, 'aggregate_checks': scientific['checks'],
            'model_reruns': 0, 'elapsed_seconds': round(time.perf_counter() - started, 3),
            'scope': 'Public byte integrity, source syntax and aggregate consistency; not raw-data replication.'}


if __name__ == '__main__':
    print(json.dumps(verify(), indent=2))
