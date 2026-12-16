"""校验 GitHub Release 的 PyAppify 索引和公开包，不读取个人配置。"""
import hashlib
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile


def check(folder, version):
    index_path = folder / 'ok-sp-win32-Windows-update.json'
    archive = folder / f'ok-sp-win32-Windows-full-{version}.zip'
    index = json.loads(index_path.read_text(encoding='utf8'))
    with archive.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    if (index['version'] != version or index['full']['file'] != archive.name
            or index['full']['sha256'] != digest or index['full']['size'] != archive.stat().st_size):
        raise ValueError('更新索引与 ZIP 不符')
    base = 'ok-sp/data/apps/ok-sp/'
    with ZipFile(archive) as bundle:
        names = set(bundle.namelist())
        if len(names) != len(bundle.namelist()) or bundle.testzip():
            raise ValueError('压缩包校验失败')
        for path in ('ok-sp/ok-sp.cmd', 'ok-sp/ok-sp-updater.cmd', base+'python/pythonw.exe',
                     base+'working/main.py', base+'working/licenses/ok-script.txt'):
            if path not in names:
                raise ValueError(f'缺少 {path}')
        meta = json.loads(bundle.read(base+'pyappify-package.json'))
        if meta['version'] != version or meta['index_name'] != index_path.name:
            raise ValueError('包版本或更新索引名无效')
        if {'type': 'github', 'repo': 'Xicheng-Z/ok-sp'} not in meta['update']['sources']:
            raise ValueError('未启用项目 GitHub 源')
        for name in names:
            path = name.replace(chr(92), '/').lower()
            if '..' in path.split('/') or path.endswith(('.mp4', '.log', '/update-settings.json')):
                raise ValueError('含非发布文件')
            if path.startswith((base+'working/configs/', base+'working/logs/', base+'working/reports/',
                                base+'working/screenshots/', base+'working/assets/templates/')) and not path.endswith('/'):
                raise ValueError('含本地配置、日志或私有模板')
    index_hash = hashlib.sha256(index_path.read_bytes()).hexdigest()
    (folder / 'SHA256SUMS.txt').write_text(
        f'{digest}  {archive.name}\n{index_hash}  {index_path.name}\n', encoding='ascii')


if __name__ == '__main__':
    check(Path(sys.argv[1]), os.environ['GITHUB_REF_NAME'])
