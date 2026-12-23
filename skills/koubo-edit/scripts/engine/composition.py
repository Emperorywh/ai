"""分镜按实录镜头编号，组内演示使用连续的成片帧时钟。渲染和质检共用同一套取景坐标。"""
from timeline import cfg, here, cache, src, W, H, read, fps, edit, data, save, rate, getprobe, ff, run, clock_scale
from functools import lru_cache
from fractions import Fraction
from pathlib import Path
import hashlib, json, math
from PIL import Image, ImageDraw, ImageFont

def even(x):
    return 2*round(x/2)

# 以竖屏短边 1728 为基准。演示区为精确的 16:9，所有偏移对齐色度平面。
unit = W/1728
dw = 32*round(50*unit)
dh = dw*9//16
left, top = even((W-dw)/2), even(852*unit)
bx, by, diameter = [even(x*unit) for x in (1240,424,400)]
timecode = f'settb=1/{Fraction(rate).numerator},setpts=N*{Fraction(rate).denominator}'

def number(v):
    if type(v) not in (int,float) or not math.isfinite(v):
        raise ValueError(f'分镜需要有限的数字，收到 {v!r}')
    return v

def fields(obj,allowed):
    if not isinstance(obj,dict) or set(obj)-set(allowed.split()):
        raise ValueError('分镜字段不正确 '+str(obj)[:240])

@lru_cache(None)
def board():
    if cfg.get('mode','host')=='host':return {},[]
    if cfg['mode']!='demo':raise ValueError('mode 应为 host 或 demo')
    obj=read(here/'分镜.json')
    fields(obj,'groups marks')
    cuts=edit()
    groups={}
    for g in obj['groups']:
        fields(g,'shots credit label tag clips')
        a,b=g['shots']
        if any(type(i)!=int for i in (a,b)) or not 1<=a<=b<=len(cuts):
            raise ValueError('分镜首尾须为有效镜头号 '+str(g['shots']))
        if not g['clips']:raise ValueError(f'镜头 {a} 缺少演示片段')
        for i in range(a,b+1):
            if i in groups:raise ValueError(f'演示分组重复包含镜头 {i}')
            groups[i]=g
    return groups,obj.get('marks',[])

def is_pip(t):
    return t['number'] in board()[0]

def geometry(t):
    x,y,d=t['face']
    side=even(min(1470*unit,max(1330*unit,4.44*d)))
    u=max(0,min(W-side,even(x-side*.5)))
    v=max(0,min(H-side,even(y-side*.465)))
    return side,u,v

def mapping(t):
    """原片像素到发布画面像素的横纵缩放及平移。"""
    if is_pip(t):
        side,x,y=geometry(t)
        s=diameter/side
        return s,s,bx-x*s,by-y*s
    w,h,x,y=t['crop']
    return W/w,H/h,-x*W/w,-y*H/h

def panel(g):
    # 在高分辨率一次绘制圆窗和圆角卡片，再下采样，避免每帧抖动。
    scale=2
    base=even(388*unit)
    img=Image.new('RGBA',(W*scale,(top+dh-base+even(40*unit))*scale),'black')
    d=ImageDraw.Draw(img)
    def box(x,y,w,h):
        return (x*scale,(y-base)*scale,(x+w)*scale-1,(y-base+h)*scale-1)
    y=top-even(110*unit)
    bg='#191A1E'
    d.rounded_rectangle(box(left,y,dw,top+dh-y),radius=round(31*unit*scale),fill=bg)
    d.rounded_rectangle(box(left,top,dw,dh),radius=round(30*unit*scale),fill=(0,0,0,0))
    d.rectangle(box(left,top,dw,even(34*unit)),fill=(0,0,0,0))
    x=left+40*unit
    for key,size,color in [('credit',43,'#FCFCFC'),('label',39,'#F5F5F6'),('tag',33,'#F9DB83')]:
        value=g.get(key,'')
        if not value:continue
        if not isinstance(value,str) or len(value)>60 or '\n' in value or '\r' in value:
            raise ValueError('请精简来源和演示标题')
        english=key=='credit' and value.isascii()
        font=ImageFont.truetype(str(cache/'fonts'/('Caption.ttf' if english else 'NotoBold.otf')),round(size*unit*scale))
        width=font.getlength(value)/scale
        if x+width>bx-32*unit:raise ValueError('演示标题会挡住圆窗，请精简 '+value)
        d.text((x*scale,((top+y)/2-base)*scale),value,font=font,fill=color,anchor='lm')
        x+=width+36*unit
        if key=='credit' and (g.get('label') or g.get('tag')):
            d.rectangle(box(x,y+36*unit,2*unit,38*unit),fill='#66686D')
            x+=32*unit
    rim=max(2,round(4*unit))
    d.ellipse(box(bx-rim,by-rim,diameter+2*rim,diameter+2*rim),fill='#FBFBFB')
    d.ellipse(box(bx+1,by+1,diameter-2,diameter-2),fill=(0,0,0,0))
    return img.resize((W,img.height//scale),Image.Resampling.LANCZOS)

@lru_cache(None)
def media(path):
    if path.drive[1:]!=':' or not path.is_file() or path.suffix.lower() not in {'.mp4','.mov','.mkv','.webm','.m4v'}:
        raise ValueError('需要本地演示视频 '+str(path))
    info=getprobe(path)
    v=next(s for s in info['streams'] if s['codec_type']=='video')
    if v.get('color_transfer') in ('smpte2084','arib-std-b67') or v.get('color_primaries')=='bt2020':
        raise ValueError('先将 HDR 或广色域演示转换成 SDR 工作副本 '+str(path))
    if v.get('sample_aspect_ratio','1:1') not in ('1:1','0:1'):
        raise ValueError('请先校准演示的像素宽高比 '+str(path))
    return float(v.get('duration') or info['format']['duration'])

def segments(g,total):
    origin=Path(cfg['sources'][0]['path']) if cfg.get('sources') else src
    last=0
    for i,c in enumerate(g['clips']):
        fields(c,'file in out until freeze crop')
        path=(origin.parent/c['file']).resolve(strict=True)
        length=media(path)
        end=round(number(c['until'])*fps) if 'until' in c else total
        if not last<end<=total:raise ValueError(f'组 {g["shots"]} 第 {i+1} 段演示出点越界或倒序')
        a=number(c['in'])
        hold=c.get('freeze',False)
        if type(hold)!=bool or (hold and 'out' in c):raise ValueError('定格只填 in 和 freeze=true')
        b=a if hold else number(c['out'])
        if not (0<=a<length and (hold or a<b<=length+.001)):
            raise ValueError(f'演示入出点无效 {path}，时长 {length:.3f} 秒')
        crop=c.get('crop',[0,0,1,1])
        x,y,w,h=map(number,crop)
        if not (0<=x<x+w<=1 and 0<=y<y+h<=1):raise ValueError('演示裁切应在画面内')
        st=path.stat()
        yield dict(file=str(path),bytes=st.st_size,mtime_ns=st.st_mtime_ns,first=last,
                   frames=end-last,start=a,stop=b,freeze=hold,crop=crop)
        last=end
    if last!=total:raise ValueError('演示未覆盖分组结尾。末段可省略 until 自动对齐')

def encode(parts,dest):
    cmd=[ff,'-nostdin','-v','error','-y','-filter_complex_threads',4]
    filters=[]
    for i,c in enumerate(parts):
        span=c['stop']-c['start']
        n=c['frames']
        cmd+=['-ss',c['start'],'-t',max(.25,span),'-threads',2,'-protocol_whitelist','file','-i',c['file']]
        f=f'[{i}:v:0]settb=AVTB,setpts=PTS-STARTPTS,'
        x,y,w,h=c['crop']
        if (x,y,w,h)!=(0,0,1,1):
            f+=f'crop=trunc(iw*{w}/2)*2:trunc(ih*{h}/2)*2:trunc(iw*{x}/2)*2:trunc(ih*{y}/2)*2,'
        if c['freeze']:f+='trim=end_frame=1,'
        else:f+=f'trim=duration={span:.9f},setpts=PTS*{n/fps/span:.10f},'
        # 只补末帧的取整差或明确指定的定格。每段以帧数截断，消除浮点秒数累计误差。
        f+=(f'scale={dw}:{dh}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos:out_color_matrix=bt709:out_range=tv,'
            f'setsar=1,pad={dw}:{dh}:(ow-iw)/2:(oh-ih)/2:color=0x16171A,format=yuv420p,'
            f'tpad=stop_mode=clone:stop_duration={n/fps+1 if c["freeze"] else .25:.6f},fps={rate},trim=end_frame={n},{timecode}[v{i}]')
        filters.append(f)
    filters.append(''.join(f'[v{i}]' for i in range(len(parts)))+f'concat=n={len(parts)}:v=1:a=0,{timecode}[demo]')
    tmp=dest.with_suffix('.part.mp4')
    run(cmd+['-filter_complex',';'.join(filters),'-map','[demo]','-an','-map_metadata','-1','-c:v','h264_nvenc',
             '-preset','p4','-rc','vbr','-cq',12,'-b:v',0,'-g',48,'-bf',0,'-colorspace','bt709','-color_primaries','bt709',
             '-color_trc','bt709','-r',rate,'-fps_mode','cfr','-video_track_timescale',clock_scale,tmp])
    v=getprobe(tmp)['streams'][0]
    if int(v['nb_frames'])!=sum(c['frames'] for c in parts):
        raise ValueError('演示帧数不足，请核对对应素材起止和帧率')
    tmp.replace(dest)

@lru_cache(None)
def prepare_group(first):
    g=board()[0][first]
    cuts=edit()
    start=cuts[first-1]['output'][0]
    stop=cuts[g['shots'][1]-1]['output'][1]
    parts=list(segments(g,stop-start))
    dest=cache/f'demo{first:03}.mp4'
    matte=dest.with_suffix('.png')
    manifest=dest.with_suffix('.json')
    stamp=hashlib.sha256(Path(__file__).read_bytes()+json.dumps([parts,dw,dh,rate],sort_keys=True).encode()).hexdigest()
    panel(g).save(matte,compress_level=1)
    if not (dest.is_file() and manifest.is_file() and read(manifest)==[stamp,dest.stat().st_size,dest.stat().st_mtime_ns]):
        encode(parts,dest)
        save(manifest,[stamp,dest.stat().st_size,dest.stat().st_mtime_ns])
    return dest,matte,stamp,start,parts

def compose(t,cmd,filt):
    g=board()[0][t['number']]
    dest,matte,stamp,base,_=prepare_group(g['shots'][0])
    start=t['output'][0]-base
    i=2 if cfg['eye_enabled'] else 1
    cmd+=['-ss',f'{max(0,(start-.25)/fps):.8f}','-threads','3','-i',str(dest),'-i',str(matte)]
    filt+=(f'[host];[{i}:v]{timecode},format=yuv420p10le,pad={W}:{H}:{left}:{top}:black[bg];'
           f'[bg][host]overlay=x={bx}:y={by}:format=yuv420p10:shortest=1:eval=init[withhost];'
           f'[{i+1}:v]scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuva420p10le[matte];'
           f'[withhost][matte]overlay=x=0:y={even(388*unit)}:format=yuv420p10:repeatlast=1:eval=init,'
           f'{timecode},setsar=1,format=yuv420p10le')
    return filt

def fingerprint(t):
    if not is_pip(t):return b''
    dest,matte,stamp,_,_=prepare_group(board()[0][t['number']]['shots'][0])
    return stamp.encode()+matte.read_bytes()

def prepare():
    groups,marks=board()
    if cfg.get('mode','host')=='host':return
    if not groups:raise ValueError('请按实录完成 制作/分镜.json，纯口播可用 mode=host')
    from annotation import events
    cuts=edit()
    visuals=events(cuts,marks)
    log=[]
    for i,g in groups.items():
        if i!=g['shots'][0]:continue
        _,_,stamp,start,parts=prepare_group(i)
        log.append(dict(shots=g['shots'],start_frame=start,parts=parts,stamp=stamp,
                        header=[g.get(k,'') for k in ('credit','label','tag')]))
    save(data/'演示时钟.json',dict(rate=rate,groups=log,marks=marks))
    print('演示',len(log),'组，圆窗',len(groups),'镜，全屏',len(cuts)-len(groups),'镜，标注',len(marks),'条')
    return visuals

if __name__=='__main__':prepare()
