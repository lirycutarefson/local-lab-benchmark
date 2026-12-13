import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import closing
import zipfile

import bench
import portable
import system_info


class PortableTests(unittest.TestCase):
    def test_workspace_transfer_when_database_has_committed_wal_data(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            source = root / 'données locales'
            app = bench.Application(source)
            app.set_language('en')
            app.write_engines([dict(system_info.DEFAULT_ENGINES[0], label='Moteur été')])
            # Keep another SQLite connection open so the row is still only in the WAL.
            with closing(sqlite3.connect(app.store.path)) as writer:
                writer.execute("INSERT INTO imports VALUES('a','[]')")
                writer.commit()
                self.assertGreater((source / 'history.sqlite3-wal').stat().st_size, 0)
                archive = root / 'backup.zip'
                with portable.workspace_lock(source):
                    portable.backup_workspace(source, archive)
                    with self.assertRaises(FileExistsError):
                        portable.backup_workspace(source, archive)
            destination = root / 'données restaurées'
            with portable.workspace_lock(destination):
                portable.restore_workspace(destination, archive, system_info.validate_engines)
                with self.assertRaises(ValueError):
                    portable.restore_workspace(destination, archive, system_info.validate_engines)
            restored = bench.Application(destination)
            self.assertEqual(restored.language, 'en')
            self.assertEqual(restored.engines[0]['label'], 'Moteur été')
            with restored.store.connect() as db:
                self.assertEqual(db.execute('SELECT sha FROM imports').fetchone()[0], 'a')

    def test_restore_rejects_non_workspace_archives_without_importing_files(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            archive = root / 'bad.zip'
            with zipfile.ZipFile(archive, 'w') as bundle:
                bundle.writestr(portable.DATABASE, 'not a database')
                bundle.writestr('../outside', 'unexpected file')
            destination = root / 'empty'
            with portable.workspace_lock(destination), self.assertRaises(ValueError):
                portable.restore_workspace(destination, archive, system_info.validate_engines)
            self.assertEqual([p.name for p in destination.iterdir()], ['application.lock'])
            self.assertFalse((root / 'outside').exists())

    def test_source_data_defaults_on_each_platform(self):
        home = Path.home()
        with patch.object(portable.sys, 'platform', 'win32'), patch.dict(portable.os.environ, {'LOCALAPPDATA': str(home / 'Local')}):
            self.assertEqual(portable.default_data_dir(), home / 'Local' / 'Local Lab Benchmark')
        with patch.object(portable.sys, 'platform', 'darwin'):
            self.assertEqual(portable.default_data_dir(), home / 'Library' / 'Application Support' / 'Local Lab Benchmark')
        with patch.object(portable.sys, 'platform', 'linux'), patch.dict(portable.os.environ, {'XDG_DATA_HOME': str(home / 'XDG')}):
            self.assertEqual(portable.default_data_dir(), home / 'XDG' / 'local-lab-benchmark')

    def test_remote_and_non_linux_do_not_probe_systemd(self):
        local = dict(system_info.DEFAULT_ENGINES[0], base_url='http://127.0.0.3:8080/v1')
        remote = dict(local, base_url='http://192.0.2.10:8080/v1', service='remote.service')
        with patch.object(system_info, 'run') as command, patch.object(system_info, 'inspect_model', return_value=({}, {})):
            self.assertEqual(system_info.exclusive(remote, [local, remote]), {})
            snapshot = system_info.snapshot(remote, {'id': 'demo'}, None)
            self.assertEqual(snapshot['telemetry_scope'], 'remote')
            self.assertEqual(snapshot['memory'], {})
            self.assertIsNone(snapshot['gpu'])
            with patch.object(system_info.sys, 'platform', 'win32'):
                self.assertEqual(system_info.exclusive(local, [local]), {})
            command.assert_not_called()
        self.assertTrue(system_info.loopback_engine(local))

    def test_sampler_without_getloadavg(self):
        with patch.object(system_info, 'run', return_value=None), patch.object(system_info.os, 'getloadavg', create=True, side_effect=AttributeError):
            sampler = system_info.Sampler()
            sampler.sample()
        self.assertNotIn('load1', sampler.samples[0])
