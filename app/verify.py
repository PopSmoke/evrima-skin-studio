"""Read-only verification of an extracted Skin Studio package."""
from pathlib import Path
import hashlib
import json

ROOT = Path(__file__).resolve().parents[1]


def verify():
    manifest = json.loads((ROOT / 'Documentation' / 'PACKAGE-MANIFEST.json').read_bytes())
    if manifest.get('format') != 'skin-studio-package-1':
        raise ValueError('Unrecognized Skin Studio manifest')
    files = manifest['files']
    print(f"Checking {len(files):,} files for Skin Studio {manifest['version']}...", flush=True)
    failed = []
    for row in files:
        path = (ROOT / row['file']).resolve()
        if not path.is_relative_to(ROOT):
            raise ValueError('File reference outside the application folder')
        try:
            if path.stat().st_size != row['bytes']:
                failed.append(row['file'])
                continue
            with path.open('rb') as stream:
                if hashlib.file_digest(stream, 'sha256').hexdigest() != row['sha256']:
                    failed.append(row['file'])
        except OSError:
            failed.append(row['file'])
    if failed:
        print('Missing, changed or unreadable files:')
        for name in failed:
            print('  ', name)
        print('Extract a fresh copy to a new folder. Keep your saved projects.')
        return 1
    print('All listed files match the release manifest.')
    return 0


if __name__ == '__main__':
    raise SystemExit(verify())
