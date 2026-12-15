"""在 Windows x64 上生成供本机测试的独立便携包。"""
import hashlib
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from urllib.request import urlretrieve
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
PYTHON_URL = 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip'
PYTHON_HASH = '4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3'
FILES = ('main.py', 'ok-sp.cmd', 'ok-sp-tools.cmd', 'src', 'docs', 'assets', 'i18n', 'README.md', 'THIRD_PARTY.md',
         'DEPENDENCIES.md', 'TEST-RESULT.txt', 'requirements.txt', 'pyappify.yml', 'licenses')


def files(folder):
    for path in folder.rglob('*'):
        if (ROOT / 'assets' / 'templates') in path.parents:
            continue  # 本地裁图仅用于私有测试
        if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc':
            yield path


def build():
    if sys.platform != 'win32' or sys.version_info[:2] != (3, 12) or struct.calcsize('P') != 8:
        raise SystemExit('请使用 Windows x64 Python 3.12 构建。')
    output = ROOT / 'dist' / 'ok-sp-win-x64.zip'
    output.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / 'python.zip'
        runtime = Path(tmp) / 'runtime'
        urlretrieve(PYTHON_URL, archive)
        if hashlib.sha256(archive.read_bytes()).hexdigest() != PYTHON_HASH:
            raise ValueError('Python 压缩包校验失败')
        with ZipFile(archive) as z:
            z.extractall(runtime)
        (runtime / 'python312._pth').write_text(
            'python312.zip\n.\n..\nLib\\site-packages\nimport site\n', encoding='ascii')
        subprocess.run([sys.executable, '-m', 'pip', 'install', '--only-binary=:all:', '--require-hashes',
                        '--no-compile', '--target', str(runtime / 'Lib/site-packages'),
                        '-r', str(ROOT / 'requirements.txt')], check=True)
        with ZipFile(output, 'w', ZIP_DEFLATED, compresslevel=5) as z:
            for item in FILES:
                path = ROOT / item
                for p in files(path) if path.is_dir() else [path]:
                    z.write(p, Path('ok-sp') / p.relative_to(ROOT))
            for p in files(runtime):
                rel = p.relative_to(runtime)
                if rel.parts[:3] != ('Lib', 'site-packages', 'bin'):
                    z.write(p, Path('ok-sp/runtime') / rel)
    print(output)


if __name__ == '__main__':
    build()
