"""Verify an extracted portable archive with an HTTP engine fixture, without Python in the launcher."""
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))
from test_bench import FakeEngine


@contextmanager
def launch(executable, cwd, *args):
    log = cwd / 'launcher.log'
    with log.open('wb') as out, subprocess.Popen(
        [str(executable), '--port', '0', '--no-open', *args], cwd=cwd, stdout=out, stderr=out
    ) as process:
        try:
            for _ in range(300):
                result = re.search(rb'Interface\s*:\s*(http://127\.0\.0\.1:[0-9]+)', log.read_bytes())
                if result:
                    try:
                        yield result.group(1).decode('ascii')
                    except Exception as error:
                        error.add_note(log.read_text(encoding='utf-8', errors='replace'))
                        raise
                    return
                if process.poll() is not None:
                    break
                time.sleep(0.1)
            raise RuntimeError(log.read_text(encoding='utf-8', errors='replace'))
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)


def request(base, path, body=None, token=None):
    headers = {'X-Bench-Language': 'en'}
    data = None
    if body is not None:
        headers.update({'Content-Type': 'application/json', 'X-Bench-Token': token})
        data = json.dumps(body).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(base + path, data=data, headers=headers), timeout=30) as response:
            return json.load(response) if response.headers['Content-Type'].startswith('application/json') else response.read()
    except urllib.error.HTTPError as error:
        raise RuntimeError(f'{path}: {error.code} {error.read().decode("utf-8")}') from error


def exercise(archive, tmp, engine_port):
    extracted = tmp / 'Programme décompressé'
    extracted.mkdir()
    cwd = tmp / 'autre dossier'
    cwd.mkdir()
    if sys.platform == 'darwin':
        subprocess.run(['ditto', '-x', '-k', str(archive), str(extracted)], check=True)
    elif os.name == 'nt':
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(extracted)
    else:
        with tarfile.open(archive, 'r:gz') as bundle:
            bundle.extractall(extracted, filter='data')
    launcher = 'local-lab-benchmark.exe' if os.name == 'nt' else (
        'Local Lab Benchmark.command' if sys.platform == 'darwin' else 'local-lab-benchmark')
    executable = extracted / 'local-lab-benchmark' / launcher

    def command(*args, check=True):
        return subprocess.run([str(executable), *map(str, args)], cwd=cwd, check=check, capture_output=True, timeout=30)

    assert b'30 scenarios' in command('--check', '--language', 'en').stdout
    with launch(executable, cwd) as base:
        state = request(base, '/api/state')
        assert Path(state['data_dir']).resolve() == (executable.parent / 'data').resolve(), state
        token = state['csrf']
        assert command('--check', check=False).returncode != 0, 'Concurrent launch must be rejected'
        assert request(base, '/api/preferences', {'language': 'en'}, token)['language'] == 'en'
        assert b'lang="en"' in request(base, '/')
        assert b"const UI_LANGUAGE=\"en\"" in request(base, '/app.js?lang=en')
        assert len(request(base, '/api/scenarios')) == 30
        engine = dict(id='test', label='Moteur simulé', base_url=f'http://127.0.0.1:{engine_port}/v1',
                      adapter='openai', llama_router=True, cache_prompt=True, tokenize_path='/tokenize')
        request(base, '/api/engines', {'engines': [engine]}, token)
        ids = []
        for _ in range(2):
            run = request(base, '/api/start', dict(
                engine_id='test', model='futur-modele-inconnu', test_ids=['G3','G10'],
                settings=dict(repeats=1, warmup=False, profiles=['glassnux-helper'], language='en'),
            ), token)
            ids.append(run['run_id'])
            for _ in range(300):
                if not request(base, '/api/state')['active']:
                    break
                time.sleep(0.1)
            session = request(base, '/api/run?id=' + ids[-1])
            assert session['summary']['success'] == 2, session
            recovery = next(t for t in session['trials'] if t['id']=='G10')
            assert json.loads(recovery['final'])['result']['missing_component']=='main.db-wal'
            assert recovery['score']['success'] and recovery['assessment']['full_success']
            assert session['trials'][0]['tool_trace'], session
    backup = tmp / 'sauvegarde.zip'
    restored = tmp / 'historique restauré'
    command('--backup', backup)
    command('--data-dir', restored, '--restore', backup)
    assert command('--data-dir', restored, '--restore', backup, check=False).returncode != 0
    with launch(executable, cwd, '--data-dir', str(restored)) as base:
        state = request(base, '/api/state')
        assert state['engines'][0]['label'] == 'Moteur simulé'
        assert b'lang="en"' in request(base, '/')
        comparison = request(base, '/api/compare', {'run_ids': ids}, state['csrf'])
        assert comparison['same_protocol'] and comparison['common_tests'] == 2, comparison
        assert request(base, '/api/export?id=' + ids[-1]).startswith(b'PK')


if __name__ == '__main__':
    archive, = (ROOT / 'packages').glob('local-lab-benchmark-*')
    engine = ThreadingHTTPServer(('127.0.0.1', 0), FakeEngine)
    threading.Thread(target=engine.serve_forever, daemon=True).start()
    try:
        with tempfile.TemporaryDirectory() as work:
            exercise(archive, Path(work), engine.server_port)
    finally:
        engine.shutdown()
        engine.server_close()
    print('Portable archive verified: Agent calls, workspace lock, backup, restore, comparison and session export.')
