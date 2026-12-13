"""Portable launcher paths, process locking and workspace transfer."""
from contextlib import closing, contextmanager
import errno
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import zipfile


DATABASE = 'history.sqlite3'
REGISTRY = 'engines.json'
PREFERENCES = 'preferences.json'


def default_data_dir(portable=False):
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent / 'data'
    if portable:
        return Path(__file__).resolve().parent / 'data'
    if sys.platform == 'win32':
        return Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local') / 'Local Lab Benchmark'
    if sys.platform == 'darwin':
        return Path.home() / 'Library' / 'Application Support' / 'Local Lab Benchmark'
    return Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local' / 'share') / 'local-lab-benchmark'


@contextmanager
def workspace_lock(folder):
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / 'application.lock').open('a+b') as handle:
        try:
            if sys.platform == 'win32':
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise
            raise ValueError('Ce dossier de données est déjà utilisé par Local Lab Benchmark. / This data folder is already in use.') from exc
        yield
    # Closing the descriptor releases the lock, including after process exit.


def write_json(path, data):
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=path.name + '.', suffix='.tmp')
    temp = Path(name)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def read_language(path):
    if path.is_file():
        data = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(data, dict) or data.get('language') not in ('fr', 'en'):
            raise ValueError('Préférence de langue invalide. / Invalid language preference.')
        return data['language']
    return 'fr'


def backup_workspace(folder, path):
    """Caller owns the workspace lock; SQLite backup includes committed WAL data."""
    database = folder / DATABASE
    if not database.is_file():
        raise ValueError('Aucun historique à sauvegarder. / No history to back up.')
    with tempfile.TemporaryDirectory() as temp_dir:
        copy = Path(temp_dir) / DATABASE
        with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True)) as source, closing(sqlite3.connect(copy)) as target:
            source.backup(target)
            target.execute('PRAGMA journal_mode=DELETE')
        archive = zipfile.ZipFile(path, 'x', compression=zipfile.ZIP_DEFLATED)
        try:
            with archive:
                archive.write(copy, DATABASE)
                for name in (REGISTRY, PREFERENCES):
                    if (folder / name).is_file():
                        archive.write(folder / name, name)
        except BaseException:
            path.unlink(missing_ok=True)
            raise


def restore_workspace(folder, path, validate_engines):
    """Restore a backup made by LLB into a fresh data folder under the lock."""
    files = (DATABASE, REGISTRY, PREFERENCES)
    if any((folder / name).exists() for name in (*files, DATABASE + '-wal', DATABASE + '-shm', DATABASE + '-journal')):
        raise ValueError('Restauration : choisis un dossier de données neuf. / Choose a fresh data folder for restore.')
    with tempfile.TemporaryDirectory(dir=folder) as temp_dir:
        stage = Path(temp_dir)
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            if DATABASE not in names or any(name not in files for name in names) or len(names) != len(set(names)):
                raise ValueError('ZIP de sauvegarde LLB attendu. / Expected an LLB backup ZIP.')
            for name in names:
                with archive.open(name) as source, (stage / name).open('xb') as target:
                    shutil.copyfileobj(source, target)
        with closing(sqlite3.connect((stage / DATABASE).as_uri() + '?mode=ro', uri=True)) as db:
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {'configurations', 'runs', 'trials', 'reviews'} <= tables or db.execute('PRAGMA user_version').fetchone()[0] > 1:
                raise ValueError('Format SQLite LLB incompatible. / Incompatible LLB database format.')
            if db.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                raise ValueError('Sauvegarde SQLite endommagée. / Damaged SQLite backup.')
        if REGISTRY in names:
            validate_engines(json.loads((stage / REGISTRY).read_text(encoding='utf-8-sig')))
        if PREFERENCES in names:
            read_language(stage / PREFERENCES)
        restored = []
        try:
            for name in names:
                (stage / name).rename(folder / name)
                restored.append(name)
        except OSError:
            for name in restored:
                (folder / name).unlink()
            raise


def external_environment():
    """Do not link system tools against libraries bundled with our executable."""
    env = os.environ.copy()
    if getattr(sys, 'frozen', False) and sys.platform.startswith('linux'):
        original = env.get('LD_LIBRARY_PATH_ORIG')
        if original is None:
            env.pop('LD_LIBRARY_PATH', None)
        else:
            env['LD_LIBRARY_PATH'] = original
    return env
