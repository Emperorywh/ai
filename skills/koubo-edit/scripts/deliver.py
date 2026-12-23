"""核对并原样交付一份已通过审片的带字幕 MP4。不会清理源文件或用户目录。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

RELEASE = '成片.mp4'


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def deliver(source, folder, probe, expected=None):
    src = source.resolve(strict=True)
    dest = folder.resolve()
    target = dest / '成片.mp4'
    if src.name != RELEASE or not src.is_file() or src.is_relative_to(dest):
        raise ValueError(f'从独立工作区选取已验收的 {RELEASE}，交付目录须与工作区分开')
    result = subprocess.check_output([str(probe), '-v', 'error', '-show_streams',
                                      '-show_format', '-of', 'json', str(src)])
    meta = json.loads(result)
    kinds = [s['codec_type'] for s in meta['streams'] if not s.get('disposition', {}).get('attached_pic')]
    if ('mp4' not in meta['format']['format_name'].split(',') or
            float(meta['format']['duration']) <= 0 or kinds.count('video') != 1 or 'audio' not in kinds):
        raise ValueError('核实发布版 MP4 的画面、时长和音轨')
    checksum = digest(src)
    if expected is not None and checksum != expected.lower():
        raise ValueError('源文件与审片摘要不同，重新验收后再交付')
    dest.mkdir(parents=True, exist_ok=True)
    if target.is_symlink() or (target.exists() and target.resolve() != target):
        raise FileExistsError('同名路径为链接，未写入')
    if target.exists():
        if target.is_file() and digest(target) == checksum:
            return target
        raise FileExistsError('已有不同的成片，保留旧片并选择独立的项目目录')
    with tempfile.NamedTemporaryFile(dir=dest, prefix='.deliver-', delete=False) as tmp:
        pending = Path(tmp.name)
    try:
        shutil.copyfile(src, pending)
        if digest(pending) != checksum:
            raise ValueError('复制校验失败，请保留原始工程')
        # 同一卷内发布，遇到其他任务抢先创建的同名文件即停止。
        if os.name == 'nt':
            pending.rename(target)
        else:
            os.link(pending, target)
    finally:
        pending.unlink(missing_ok=True)
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--sha256', required=True, help='已验收文件的 SHA-256')
    local = Path('D:/KouboStudio/runtime/bin/ffprobe.exe')
    parser.add_argument('--ffprobe', default=os.getenv('FFPROBE') or (str(local) if local.is_file() else 'ffprobe'))
    args = parser.parse_args()
    print(deliver(args.source, args.folder, args.ffprobe, args.sha256))


if __name__ == '__main__':
    main()
