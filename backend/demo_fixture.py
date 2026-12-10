"""Export or restore an isolated reconstruction demo without account credentials."""
import argparse
from getpass import getpass
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
from shutil import copyfileobj
import sqlite3
import tempfile
import time
from uuid import UUID, uuid4
from zipfile import ZIP_DEFLATED, ZipFile


DEFAULT_ROOT = Path(__file__).resolve().parent / 'cache' / 'agent3d-demo'
SUFFIXES = {'.jpg', '.jpeg', '.png', '.glb'}
PRIVATE_FIELD = re.compile(r'password|access.?token|secret|credential|api.?key|email|ticket|authorization|cookie', re.I)


def public_record(value):
    if isinstance(value, dict):
        return {key: public_record(item) for key, item in value.items()
                if key != 'owner_id' and not PRIVATE_FIELD.search(key)}
    if isinstance(value, list):
        return [public_record(item) for item in value]
    return value


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def owned_file(path, allowed):
    if path.suffix.lower() not in SUFFIXES or any(
        re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*', part) is None for part in path.parts
    ):
        return False
    return len(path.parts) <= 2 and path.parts[0].partition('.')[0] in allowed


def export_fixture(root, archive, source_username):
    if source_username is None:
        source_username = json.loads((root / 'login.json').read_text(encoding='utf-8-sig'))['username']
    with sqlite3.connect((root / 'demo.sqlite3').resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('BEGIN')
        row = db.execute('SELECT id FROM users WHERE username=?', (source_username,)).fetchone()
        if row is None:
            raise ValueError('demo account was not found')
        owner = row[0]
        tasks = [{'id': task, 'created': created, 'data': public_record(json.loads(data))}
                 for task, created, data in db.execute(
                     'SELECT id,created,data FROM reconstructions WHERE owner_id=? ORDER BY created', (owner,))]
        saved = list(db.execute('SELECT task_id,created FROM saved_models WHERE user_id=?', (owner,)))
        events = list(db.execute('SELECT artifact_id,kind,duration,created FROM events WHERE user_id=?', (owner,)))
        favorites = list(db.execute('SELECT artifact_id,created FROM favorites WHERE user_id=?', (owner,)))

    if any(task['data']['status'] == 'processing' or
           (task['data'].get('refinement') or {}).get('status') == 'processing' for task in tasks):
        raise ValueError('complete the demo reconstructions before taking a snapshot')
    allowed = {task['id'] for task in tasks}
    models = root / 'models'
    assets = {}
    blobs = {}
    for path in sorted(models.rglob('*')):
        relative = path.relative_to(models)
        if not path.is_file() or path.is_symlink() or not owned_file(relative, allowed):
            continue
        digest = sha256(path)
        assets[relative.as_posix()] = digest
        blobs.setdefault(digest, path)
    listing = {'format': 1, 'tasks': tasks, 'saved': saved, 'events': events, 'favorites': favorites, 'assets': assets}
    archive.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(archive, 'x', compression=ZIP_DEFLATED, compresslevel=3) as pack:
        pack.writestr('manifest.json', json.dumps(listing, ensure_ascii=False, separators=(',', ':')))
        for digest, path in blobs.items():
            pack.write(path, f'assets/{digest}')
    print(f'Exported {len(tasks)} records and {len(assets)} files as {len(blobs)} unique assets.')


def restore_fixture(root, archive, username):
    if root.exists():
        raise ValueError(f'demo directory already exists: {root}')
    password = getpass('New local demo password: ')
    if not (2 <= len(username.strip()) <= 40 and 8 <= len(password) <= 128):
        raise ValueError('username must be 2–40 characters and password 8–128 characters')
    from app import storage
    from app.platform_routes import password_hash

    root.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root.parent) as scratch, ZipFile(archive) as pack:
        stage = Path(scratch) / 'demo'
        stage.mkdir()
        listing = json.loads(pack.read('manifest.json'))
        if listing['format'] != 1:
            raise ValueError('unsupported demo archive format')
        allowed = {str(UUID(task['id'])) for task in listing['tasks']}
        cached = {}
        for location, digest in listing['assets'].items():
            relative = PurePosixPath(location)
            if not owned_file(relative, allowed) or re.fullmatch(r'[a-f0-9]{64}', digest) is None:
                raise ValueError('invalid demo asset path or checksum')
            target = stage / 'models' / Path(*relative.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            if digest not in cached:
                with pack.open(f'assets/{digest}') as source, target.open('xb') as dest:
                    copyfileobj(source, dest)
                if sha256(target) != digest:
                    raise ValueError(f'corrupt demo asset: {location}')
                cached[digest] = target
            else:
                with cached[digest].open('rb') as source, target.open('xb') as dest:
                    copyfileobj(source, dest)
        storage.DB_PATH = str(stage / 'demo.sqlite3')
        storage.initialize()
        owner = str(uuid4())
        with storage.connect() as db:
            db.execute('INSERT INTO users VALUES(?,?,?,?)', (owner, username.strip(), password_hash(password), time.time()))
            db.executemany('INSERT INTO reconstructions VALUES(?,?,?,?)', [
                (task['id'], owner, json.dumps(task['data'], ensure_ascii=False), task['created'])
                for task in listing['tasks']
            ])
            db.executemany('INSERT INTO saved_models VALUES(?,?,?)', [(owner, *row) for row in listing['saved']])
            db.executemany('INSERT INTO events(user_id,artifact_id,kind,duration,created) VALUES(?,?,?,?,?)',
                           [(owner, *row) for row in listing['events']])
            db.executemany('INSERT INTO favorites VALUES(?,?,?)', [(owner, *row) for row in listing['favorites']])
        stage.rename(root)
    print(f'Restored {len(listing["tasks"])} records. Run start.ps1 -Demo and sign in as {username.strip()}.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['export', 'restore'])
    parser.add_argument('archive', type=Path)
    parser.add_argument('--demo-dir', type=Path, default=DEFAULT_ROOT)
    parser.add_argument('--username', help='existing local username for export, new local username for restore')
    args = parser.parse_args()
    root = args.demo_dir.resolve()
    if args.action == 'export':
        export_fixture(root, args.archive, args.username)
    else:
        restore_fixture(root, args.archive, args.username or 'reconstruction-demo')


if __name__ == '__main__':
    main()
