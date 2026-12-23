"""从相机原片直接分段双路编码。缓存指纹随时间轴、眼区缓存、字幕和编码设置更新。"""
from gaze import *
import composition
renders=cache/'renders';renders.mkdir(exist_ok=True)
def encoder():
    return ['-an','-map_metadata','-1','-c:v','hevc_nvenc','-preset','p5','-tune','hq','-profile:v','main10',
        '-pix_fmt','p010le','-rc','vbr','-cq','16','-b:v','0','-maxrate','140M','-bufsize','240M',
        '-multipass','qres','-rc-lookahead','19','-g','120','-bf','3','-b_ref_mode','middle',
        '-spatial-aq','1','-aq-strength','6','-temporal-aq','1','-r',rate,'-fps_mode','cfr',
        '-colorspace','bt709','-color_trc','bt709','-color_primaries','bt709','-color_range','tv',
        '-video_track_timescale',str(clock_scale),'-movie_timescale',str(clock_scale),'-tag:v','hvc1']
def shotcmd(t,subs=True):
    path=patch(t);x,y=offset(t)
    a,b=t['source'];m,n=t['output'];n-=m
    if cfg['eye_enabled']:assert path.is_file() and path.stat().st_size==(b-a)*pw*ph*3
    cmd=sourcecmd(t)+['-y','-filter_complex_threads','6']
    if cfg['eye_enabled']:cmd+=['-f','rawvideo','-pix_fmt','yuv420p10le','-s',f'{pw}x{ph}','-r',rate,'-i',str(path)]
    cw,ch,dx,dy=t['crop']
    sw,sh,resize=W,H,'spline36'
    if composition.is_pip(t):
        cw,dx,dy=composition.geometry(t)
        ch=cw
        sw=sh=composition.diameter
        resize='lanczos'
    # 平滑提升中间调，避免白窗和暗衣过曝、压黑。保留相机肤色。
    grade="lutyuv=y='clip(val+13*sin((val-64)*PI/876),64,940)':u='512+(val-512)*0.988':v='512+(val-512)*0.988'"
    grade=grade.replace('+13*sin',f"+({float(cfg['midtones'])})*sin").replace('0.988',str(float(cfg['saturation'])))
    pick=f"select='gt(ceil((n+1)*{n}/{b-a}-0.5),ceil(n*{n}/{b-a}-0.5))',"
    filt=(f'[0:v:0]trim=end_frame={b-a},setpts=PTS-STARTPTS,format=yuv420p10le[master];'
          f'[1:v]format=yuva420p10le[eyes];[master][eyes]overlay=x={x+ox}:y={y+oy}:format=yuv420p10:shortest=1:eval=init,'
          +pick+f'settb=1/{Fraction(rate).numerator},setpts=N*{Fraction(rate).denominator},crop={cw}:{ch}:{dx}:{dy},zscale=w={sw}:h={sh}:f={resize},setsar=1,'
          +grade+',format=yuv420p10le')
    if not cfg['eye_enabled']:
        filt=f'[0:v:0]trim=end_frame={b-a},setpts=PTS-STARTPTS,format=yuv420p10le,'+filt[filt.index(pick):]
    if composition.is_pip(t):filt=composition.compose(t,cmd,filt)
    if marks(t):filt+=f',ass=mark{t["number"]:02}.ass:fontsdir=fonts,format=yuv420p10le'
    if subs:
        filt+=f',split=2[clean][withtext];[withtext]ass=seg{t["number"]:02}.ass:fontsdir=fonts,format=yuv420p10le[sub]'
    else:filt+='[clean]'
    return cmd+['-filter_complex',filt]
@composition.lru_cache(None)
def visuals():
    return composition.prepare() or {}
def marks(t):
    return visuals().get(t['number'],b'')
def name(t,ver):
    return renders/f"{t['number']:02}_{ver}.mp4"
def shot(t,subs=True):
    start=time.time()
    idx=t['number'];n=t['output'][1]-t['output'][0]
    cmd=shotcmd(t,subs)
    vers='AB' if subs else 'A'
    for ver in vers:
        v='clean' if ver=='A' else 'sub'
        cmd+=['-map','['+v+']','-frames:v',str(n),*encoder(),str(name(t,ver).with_suffix('.part.mp4'))]
    manifest=renders/f'{idx:02}.json'
    ass=(cache/f'seg{idx:02}.ass').read_bytes() if subs else b''
    # 分镜内容、字幕、字体、命令或渲染代码改变时重新出片。避免错用同名缓存。
    state=str([cfg['key'],t,key(t),[(a.name,a.stat().st_size,a.stat().st_mtime_ns) for a in sorted((cache/'fonts').glob('*'))]])
    stamp=hashlib.sha256(str(cmd).encode()+ass+state.encode()+Path(__file__).read_bytes()+composition.fingerprint(t)+marks(t)).hexdigest()
    if manifest.exists() and read(manifest)['sha']==stamp and all(name(t,v).exists() for v in vers):
        return
    with (renders/f'{idx:02}.log').open('wb') as f:
        ret=sp.run(cmd,cwd=cache,stderr=f)
    if ret.returncode:raise RuntimeError((renders/f'{idx:02}.log').read_text(errors='replace')[-3000:])
    for ver in vers:
        final=name(t,ver);partial=final.with_suffix('.part.mp4')
        info=getprobe(partial)['streams'][0]
        assert int(info['nb_frames'])==n and info['pix_fmt']=='yuv420p10le',(idx,n,info)
        partial.replace(final)
    save(manifest,{'sha':stamp,'n':n})
    print(f'{idx:02} {n:3} frames {time.time()-start:.1f}s {n/(time.time()-start):.1f} fps',flush=True)
def join():
    for v,file in [('A','精剪纯净版.mp4'),('B','成片.mp4')]:
        lines=[]
        for t in edit():
            lines.append("file '"+name(t,v).name+"'")
            lines.append('duration %.9f'%((t['output'][1]-t['output'][0])/fps))
        listing=renders/f'{v}.ffconcat';listing.write_text('\n'.join(lines)+'\n',encoding='ascii')
        dest=out/file
        tmpfile=dest.with_suffix('.part.mp4')
        # concat 的时长以微秒累计。将每帧显示与解码时间同时吸附回原始格点。
        tick=Fraction(clock_scale,1)/Fraction(rate)
        fix=['-bsf:v',f'setts=pts=round(PTS/{int(tick)})*{int(tick)}:dts=round(DTS/{int(tick)})*{int(tick)}:duration={int(tick)}'] if tick.denominator==1 else []
        run([ff,'-nostdin','-v','warning','-y','-f','concat','-safe',0,'-i',listing,'-i',cache/'master.wav',
             '-map','0:v:0','-map','1:a:0','-c:v','copy',*fix,'-tag:v','hvc1','-video_track_timescale',clock_scale,'-movie_timescale',clock_scale,
             '-c:a','aac','-ar',R,'-b:a','320k','-metadata','title='+cfg['title'],'-movflags','+faststart',tmpfile])
        tmpfile.replace(dest)
        print(dest,getprobe(dest)['format']['duration'],flush=True)
if __name__=='__main__':
    times=edit()
    if 'join' in sys.argv:join()
    elif 'test' in sys.argv:shot(times[0],False)
    else:
        for t in times:
            if len(sys.argv)==1 or str(t['number']) in sys.argv:shot(t)
        if len(sys.argv)==1:join()

