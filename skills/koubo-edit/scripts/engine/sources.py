"""同规格本机原片映射到一个帧时钟。初始化器用隔离模式导入，不能依赖项目配置。"""
from fractions import Fraction
from pathlib import Path
import json
import subprocess as sp

RATE = 48000
MATCH = ('index', 'codec_name', 'profile', 'level', 'pix_fmt', 'width', 'height',
         'sample_aspect_ratio', 'color_range', 'color_space', 'color_transfer',
         'color_primaries', 'time_base', 'r_frame_rate', 'extradata_hash')


def _probe(rt, path):
    info = json.loads(sp.check_output([
        rt/'bin/ffprobe.exe', '-v', 'error', '-protocol_whitelist', 'file', '-show_streams',
        '-show_format', '-show_data_hash', 'sha256', '-of', 'json', path]))
    videos = [s for s in info['streams'] if s['codec_type'] == 'video'
              and not s['disposition'].get('attached_pic')]
    audio = [s for s in info['streams'] if s['codec_type'] == 'audio']
    if len(videos) != 1 or len(audio) != 1:
        raise ValueError(f'{path} 请先明确选择一条主画面和一条口播音轨')
    v, a = videos[0], audio[0]
    if v['codec_name'] not in ('h264', 'hevc') or not v.get('extradata_hash'):
        raise ValueError(f'{path} 无法验证无损拼接所需的 H.264 或 HEVC 编码参数')
    if any(s.get('rotation', 0) for s in v.get('side_data_list', [])):
        raise ValueError(f'{path} 请先校准旋转方向')
    fps = Fraction(v['r_frame_rate'])
    start = Fraction(v.get('start_time', '0'))
    delta = Fraction(a.get('start_time', '0')) - start
    if fps <= 0 or abs(delta)*fps > .5 or abs(start - Fraction(info['format'].get('start_time', '0')))*fps > .5:
        raise ValueError(f'{path} 请先校准音视频起始时钟')
    return v, a, fps, round(delta*RATE)


def _frames(rt, path, video, fps):
    # 按显示顺序检查时钟，避免把 B 帧当成变帧率。
    raw = sp.check_output([rt/'bin/ffprobe.exe', '-v', 'error', '-protocol_whitelist', 'file',
                           '-select_streams', str(video['index']), '-show_entries', 'packet=pts,flags',
                           '-of', 'csv=p=0', path])
    rows = [r.split(b',') for r in raw.splitlines() if r.strip()]
    if not rows or b'K' not in rows[0][1] or any(r[0] == b'N/A' for r in rows):
        raise ValueError(f'{path} 首帧不可独立解码或缺少显示时间戳')
    pts = sorted(int(r[0]) for r in rows)
    unit = float(Fraction(video['time_base'])*fps)
    if (len(pts) != int(video.get('nb_frames', len(pts))) or
            any(abs((t-pts[0])*unit-i) > min(.5, unit+.00001) for i, t in enumerate(pts))):
        raise ValueError(f'{path} 帧数或时钟不连续，请先校准为恒定帧率或分开处理')
    return len(pts)


def assemble(paths, cache, rt):
    """按传入顺序拼接。返回缓存 MOV 与按原片顺序排列的时间映射，所有出点均不含末帧。"""
    paths = [Path(p).resolve(strict=True) for p in paths]
    if len(paths) < 2 or len(set(paths)) != len(paths):
        raise ValueError('多段输入请指定至少两个不同的口播文件')
    cache, rt = Path(cache).resolve(strict=True), Path(rt).resolve(strict=True)
    dest, listing = cache/'sources.mov', cache/'sources.ffconcat'
    if dest.exists() or listing.exists():
        raise FileExistsError('多段缓存已存在，未覆盖。请使用独立工程')
    files, parts, inputs, chains = [], ['ffconcat version 1.0'], [], []
    total = 0
    for i, p in enumerate(paths):
        if not p.is_file() or '\r' in str(p) or '\n' in str(p):
            raise ValueError(f'需要本地原片文件 {p}')
        st = p.stat()
        v, a, fps, delay = _probe(rt, p)
        if not i:
            first = v
        diff = [key for key in MATCH if v.get(key) != first.get(key)]
        if diff:
            raise ValueError(f'{p} 与首段不兼容，需分开处理或先统一 {", ".join(diff)}')
        n = _frames(rt, p, v, fps)
        start, end = total/fps, (total+n)/fps
        s0, s1 = round(start*RATE), round(end*RATE)
        if 'duration' in a and abs(Fraction(a['duration']) - n/fps) > max(.1, 2/fps):
            raise ValueError(f'{p} 音轨与画面长度相差过大，请先检查缺音或时钟漂移')
        files.append(dict(path=str(p), bytes=st.st_size, mtime_ns=st.st_mtime_ns,
                          start_frame=total, frames=n, start_sec=float(start), end_sec=float(end),
                          start_sample=s0, end_sample=s1, audio_delay_samples=delay))
        total += n
        name = p.as_posix().replace("'", "'\\''")
        # ffconcat 的 duration 精度为微秒。同样用累计边界消除长串素材的取整漂移。
        us = round(end*1_000_000) - round(start*1_000_000)
        parts += [f"file '{name}'", f'duration {us}us']
        inputs += ['-protocol_whitelist', 'file', '-i', p]
        # 每个文件单独解码，消除 AAC 编码填充。累计取整，避免每个接缝积累一份小数误差。
        shift = f'adelay={delay}S:all=1,' if delay > 0 else (f'atrim=start_sample={-delay},' if delay else '')
        chains.append(f'[{i+1}:a:0]aresample={RATE},aformat=sample_fmts=flt:channel_layouts=stereo,'
                      f'{shift}apad=whole_len={s1-s0},atrim=end_sample={s1-s0},asetpts=N/SR/TB[a{i}]')
    chains.append(''.join(f'[a{i}]' for i in range(len(paths)))+
                  f'concat=n={len(paths)}:v=0:a=1,asetpts=N/SR/TB[voice]')
    with listing.open('x', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(parts)+'\n')
    tag = ['-tag:v', 'hvc1'] if first['codec_name'] == 'hevc' else []
    sp.run([rt/'bin/ffmpeg.exe', '-nostdin', '-n', '-v', 'error', '-xerror', '-copyts',
            '-protocol_whitelist', 'file', '-f', 'concat', '-safe', '0', '-auto_convert', '0', '-i', listing,
            *inputs, '-filter_complex', ';'.join(chains), '-map', f"0:{first['index']}", '-map', '[voice]',
            '-map_metadata', '-1', '-map_chapters', '-1', '-c:v', 'copy', *tag, '-c:a', 'pcm_f32le', dest],
           check=True)
    v, a, result_fps, delay = _probe(rt, dest)
    if (result_fps != fps or delay or _frames(rt, dest, v, fps) != total or
            int(a['duration_ts'])*Fraction(a['time_base'])*RATE != s1):
        raise ValueError('拼接后帧时钟、帧数或采样数不符，请分开处理')
    return dest, files
