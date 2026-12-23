"""公共配置，素材、模型位置均由项目文件给出。"""
from pathlib import Path
import os, json, sys, subprocess as sp, math, time
from fractions import Fraction
import numpy as np
def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))
def save(path,data):
    t=Path(str(path)+'.part')
    t.write_text(json.dumps(data,ensure_ascii=False,indent=1),encoding='utf8')
    t.replace(path)
here=Path(__file__).resolve().parent
root=here.parent
cfg=read(here/'project.json')
rt=Path(cfg['runtime']).resolve()
cache=Path(cfg['cache']).resolve()
if cache.name!=cfg['key'] or cache.parent!=rt.parent/'projects':raise ValueError('项目缓存路径与编号不匹配，请检查 project.json')
data=here/'数据'
out=(root/cfg['output']).resolve()
src=Path(cfg['source']).resolve(strict=True)
if root not in out.parents or out==here or here in out.parents or src.is_relative_to(out):
    raise ValueError('请为此工程指定独立的交付子目录，不能与输入或制作目录共用')
if (src.stat().st_size,src.stat().st_mtime_ns)!=(cfg['source_bytes'],cfg['source_mtime']):
    raise ValueError('原片已变化。请新建工程，避免错用缓存')
for source in cfg.get('sources',[]):
    p=Path(source['path'])
    if not p.is_file() or (p.stat().st_size,p.stat().st_mtime_ns)!=(source['bytes'],source['mtime_ns']):
        raise ValueError('口播原片已变化或丢失，请检查原片及工程映射 '+str(p))
def save_image(path,im,params=None):
    # OpenCV 在部分 Windows 构建下无法向中文目录直接写图。
    import cv2
    path=Path(path)
    ok,raw=cv2.imencode(path.suffix,im,params or [])
    if not ok:raise IOError(path)
    path.write_bytes(raw.tobytes())
for folder in (cache,data,out):folder.mkdir(exist_ok=True,parents=True)
ref=Path(cfg['script']) if cfg.get('script') else data/'实录底稿.txt'
if ref.resolve().is_relative_to(out):raise ValueError('台本不能放在交付目录内')
script=[l.strip() for l in ref.read_text(encoding='utf-8-sig').splitlines() if l.strip()] if ref.exists() else []
if cfg.get('script') and not script:raise ValueError('台本缺失或为空')
ff=str(rt/'bin'/'ffmpeg.exe')
probe=str(rt/'bin'/'ffprobe.exe')
def run(args,**kw):
    return sp.run(list(map(str,args)),check=True,**kw)
def getprobe(path):
    return json.loads(sp.check_output([probe,'-v','error','-show_format','-show_streams','-of','json',str(path)]))
meta=getprobe(src)
vs=next(s for s in meta['streams'] if s['codec_type']=='video' and not s['disposition']['attached_pic'])
W,H=vs['width'],vs['height']
rate=vs['r_frame_rate']
fps=float(Fraction(rate))
step=cfg.get('proxy_step',max(1,round(fps/15)))
PX=432;PY=2*round(H*PX/W/2)
clock_scale=math.lcm(60000,Fraction(rate).numerator)
def check_picture():
    av=[s for s in meta['streams'] if s['codec_type']=='audio']
    if not av:raise ValueError('原片没有音轨')
    if abs(float(av[0].get('start_time',0))-float(vs.get('start_time',0)))>.5/fps:
        raise ValueError('音视频起始时钟不同，先校准时差')
    if any(x.get('rotation',0) for x in vs.get('side_data_list',[])) or vs.get('sample_aspect_ratio','1:1') not in ('1:1','0:1'):
        raise ValueError('先校准旋转矩阵或非方形像素')
def check_render():
    check_picture()
    if W*16!=H*9 or W%2 or H%2 or (cfg['eye_enabled'] and W<896):
        raise ValueError('默认视觉方案为 9:16 竖屏，眼区要求短边至少 896 像素。需适配本片构图、字幕及质检坐标')
    if vs.get('color_space') not in (None,'bt709') or vs.get('color_transfer') not in (None,'bt709') or vs.get('color_primaries') not in (None,'bt709') or vs.get('color_range')=='pc':
        raise ValueError('当前渲染预设为 BT.709 SDR 视频范围。请先适配真实色彩链')
    if vs.get('pix_fmt') not in ('yuv420p','yuv420p10le'):
        raise ValueError('先适配素材的位深与像素格式')
    if clock_scale>2000000000:raise ValueError('请先校准不规则帧时钟')

R=48000
def prepare():
    check_picture()
    info=getprobe(src)
    save(data/'原片.json',info)
    with (data/'帧时钟.csv').open('wb') as f:
        run([probe,'-v','error','-select_streams','v:0','-show_entries','packet=pts,duration,flags','-of','csv=p=0',src],stdout=f)
    pts=np.sort(np.loadtxt(data/'帧时钟.csv',delimiter=',',usecols=0))
    if np.max(abs((pts-pts[0])*float(Fraction(vs['time_base']))-np.arange(len(pts))/fps))>0.51/fps:
        raise ValueError('当前时间轴针对恒定帧率。请先按实际 PTS 校准此新素材。')
    run([ff,'-y','-v','error','-i',src,'-map','0:a:0','-ar',R,'-ac',2,'-c:a','pcm_f32le',cache/'orig.wav','-map','0:a:0','-ar',16000,'-ac',1,'-c:a','pcm_s16le',cache/'asr.wav'])
    run([ff,'-y','-v','error','-hwaccel','cuda','-c:v',vs['codec_name']+'_cuvid','-resize',f'{PX}x{PY}','-i',src,'-map','0:v:0','-map_metadata','-1','-vf',f"select=not(mod(n\\,{step})),format=yuv420p",'-r',str(Fraction(rate)/step),'-c:v','h264_nvenc','-preset','p4','-cq',15,'-b:v',0,cache/'proxy.mp4'])
