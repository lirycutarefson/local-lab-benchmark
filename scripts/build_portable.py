"""Build a native portable archive; run from the project directory."""
from pathlib import Path
from importlib.metadata import distribution
import platform
import shutil
import subprocess
import sys
import sysconfig

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bench import VERSION


def main():
    system = {'Linux': 'linux', 'Windows': 'windows', 'Darwin': 'macos'}[platform.system()]
    architecture = {'amd64': 'x86_64', 'x86_64': 'x86_64', 'arm64': 'arm64', 'aarch64': 'arm64'}[platform.machine().lower()]
    name = 'local-lab-benchmark'
    dist = ROOT / 'dist'
    packages = ROOT / 'packages'
    app = dist / name
    subprocess.run([
        sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--onedir', '--noupx',
        '--name', name, '--distpath', str(dist), '--workpath', str(ROOT / 'build'),
        '--specpath', str(ROOT / 'build'), '--add-data', str(ROOT / 'web') + ':web',
        '--add-data', str(ROOT / 'translations.tsv') + ':.', str(ROOT / 'bench.py'),
    ], check=True, cwd=ROOT)
    if system == 'macos':
        launcher = app / 'Local Lab Benchmark.command'
        launcher.write_text('#!/bin/sh\nexec "$(dirname "$0")/local-lab-benchmark" "$@"\n', encoding='utf-8')
        launcher.chmod(0o755)
    for docs in ('LICENSE', 'README.md', 'README.fr.md', 'CHANGELOG.md'):
        shutil.copyfile(ROOT / docs, app / docs)
    licenses = app / 'licenses'
    licenses.mkdir()
    python_license = next(path for path in (
        Path(sysconfig.get_path('stdlib')) / 'LICENSE.txt',
        Path(sys.base_prefix) / 'LICENSE.txt',
        Path(sys.base_prefix) / 'LICENSE',
    ) if path.is_file())
    shutil.copyfile(python_license, licenses / 'Python.txt')
    pyinstaller = distribution('pyinstaller')
    bootloader_license = next(path for path in pyinstaller.files if path.name == 'COPYING.txt')
    shutil.copyfile(pyinstaller.locate_file(bootloader_license), licenses / 'PyInstaller.txt')
    packages.mkdir(exist_ok=True)
    stem = packages / f'{name}-{VERSION}-{system}-{architecture}'
    if system == 'macos':
        archive = Path(str(stem) + '.zip')
        archive.unlink(missing_ok=True)
        subprocess.run(['ditto', '-c', '-k', '--keepParent', str(app), str(archive)], check=True)
    else:
        # Tar preserves executable bits and onedir symbolic links on Linux.
        archive = Path(shutil.make_archive(str(stem), 'gztar' if system == 'linux' else 'zip', dist, name))
    print(archive)


if __name__ == '__main__':
    main()
